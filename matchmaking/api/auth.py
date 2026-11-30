"""
Logging in, registering and logging out, and the logged-in user.

Login, registration and logout are open to anonymous clients, but they need
the CSRF token like every other POST, so another site can't log a browser in
or out. `GET /auth/csrf` gives a client the token.

Passwords are hashed and checked (about 0.1 s each) outside any transaction:
on SQLite, an open transaction would block every other writer, including the
matchmaker, until it ends.

Logging in and registering are rate-limited per client address
(`settings.THROTTLE_RATES`, `throttling.py`): they check passwords, which is
slow on purpose, and logging in is how passwords get guessed. The admin's
login form counts against the same limit as logging in here.
"""

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.forms import UserCreationForm, UsernameField
from django.db import IntegrityError, transaction
from django.http import HttpRequest
from django.middleware.csrf import get_token
from ninja import Field, Router, Schema, Status
from ninja.errors import ValidationError
from pydantic import field_validator

from matchmaking.api.common import user_ref
from matchmaking.api.errors import ApiError, ErrorCode, error_responses, field_error
from matchmaking.api.schemas import UserOut
from matchmaking.api.security import csrf_auth
from matchmaking.api.throttling import FixedWindowThrottle

router = Router(tags=["auth"])

REGISTER_USERNAME_LOC = ["body", "payload", "username"]
REGISTER_PASSWORD_LOC = ["body", "payload", "password"]

# Where the errors of each registration form field go in a 422 response. The
# form has two password fields and reports the password rules on the second.
# Errors that belong to no field go to the whole payload.
REGISTER_ERROR_LOCS = {
    "username": REGISTER_USERNAME_LOC,
    "password1": REGISTER_PASSWORD_LOC,
    "password2": REGISTER_PASSWORD_LOC,
}

# The old login form's username field. It strips surrounding whitespace and
# applies NFKC normalisation, as registration does.
LOGIN_USERNAME_FIELD = UsernameField(
    max_length=get_user_model()._meta.get_field("username").max_length
)


class CsrfOut(Schema):
    csrf_token: str


class CurrentUserOut(UserOut):
    # Whether the user may open the admin, at /admin/. Only this schema says
    # so: `UserOut`, which shows users to each other, doesn't reveal who is staff.
    is_staff: bool


def current_user(user) -> dict:
    """The logged-in user as `CurrentUserOut`."""
    return {**user_ref(user), "is_staff": user.is_staff}


class LoginIn(Schema):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)

    @field_validator("username", mode="before")
    @classmethod
    def clean_username(cls, value):
        # Before the length check, so a blank username counts as empty. Other
        # types are left for the type check to reject.
        if isinstance(value, str):
            return LOGIN_USERNAME_FIELD.to_python(value)
        return value


class RegisterIn(Schema):
    # No length limits: the registration form reports an empty field along
    # with every other error
    username: str
    password: str  # sent once: the client checks the confirmation itself


def registration_errors(form: UserCreationForm) -> list[dict]:
    """Every error of an invalid registration form, as field errors in `RegisterIn`, each once."""
    errors = []
    for field, field_errors in form.errors.items():
        loc = REGISTER_ERROR_LOCS.get(field, ["body", "payload"])
        # The formatted messages; `ValidationError.message` is the template
        for error in field_errors.get_json_data():
            entry = field_error(loc, error["message"], error["code"] or "invalid")
            if entry not in errors:
                errors.append(entry)
    return errors


@router.get("/auth/csrf", auth=None, response={200: CsrfOut})
def get_csrf_token(request: HttpRequest):
    """
    Set the `csrftoken` cookie, and return a token for the `X-CSRFToken`
    header that POST, PUT, PATCH and DELETE requests need. The cookie's value
    works as well. Logging in and registering replace the cookie, so read it
    before each request.
    """
    return {"csrf_token": get_token(request)}


@router.post(
    "/auth/login",
    auth=csrf_auth,
    throttle=FixedWindowThrottle("login"),
    response={200: CurrentUserOut, **error_responses(400, 403, 422, 429)},
)
def log_in(request: HttpRequest, payload: LoginIn):
    """
    Log in, switching users if someone else is logged in. Usernames are
    case-sensitive, and cleaned as at registration: surrounding whitespace is
    ignored, and they are NFKC-normalised. A wrong username or password, or a
    deactivated account, returns 400 `invalid_credentials`. The response sets
    new session and CSRF cookies.

    Too many attempts from one address (30 a minute by default, counted with
    the admin's login form) return 429 `too_many_requests`, with the seconds
    to wait in `Retry-After`.
    """
    # No username has a NUL character, and PostgreSQL refuses one in a query
    user = None
    if "\x00" not in payload.username:
        user = authenticate(request, username=payload.username, password=payload.password)
    if user is None:
        raise ApiError(
            400, ErrorCode.invalid_credentials, "Your username and password didn't match."
        )
    login(request, user)
    return current_user(user)


@router.post("/auth/logout", auth=csrf_auth, response={204: None, **error_responses(403)})
def log_out(request: HttpRequest):
    """
    Log out; also succeeds when nobody is logged in. The CSRF token stays
    valid. A search in progress isn't stopped: without heartbeats it pauses.
    """
    logout(request)
    return Status(204, None)


@router.post(
    "/auth/register",
    auth=csrf_auth,
    throttle=FixedWindowThrottle("register"),
    response={201: CurrentUserOut, **error_responses(403, 422, 429)},
)
def register(request: HttpRequest, payload: RegisterIn):
    """
    Create an account and log in to it, switching users if someone else is
    logged in. Every problem with the username and the password is returned
    at once, as 422 errors at `username` and `password`. The response sets new
    session and CSRF cookies.

    Too many registrations from one address (60 an hour by default) return 429
    `too_many_requests`, with the seconds to wait in `Retry-After`.
    """
    form = UserCreationForm(
        data={
            "username": payload.username,
            "password1": payload.password,
            "password2": payload.password,
        }
    )
    if not form.is_valid():
        raise ValidationError(registration_errors(form))

    user = form.save(commit=False)  # hashes the password, before the transaction
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError:
        # Someone else registered the username after the form checked it
        message = user._meta.get_field("username").error_messages["unique"]
        raise ValidationError(
            [field_error(REGISTER_USERNAME_LOC, str(message), "unique")]
        ) from None

    login(request, user)
    return Status(201, current_user(user))


@router.get("/me", response={200: CurrentUserOut, **error_responses(401)})
def me(request: HttpRequest):
    """The logged-in user, and whether they may open the admin."""
    return current_user(request.user)
