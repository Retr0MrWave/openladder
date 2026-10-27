from django.http import HttpRequest
from ninja import Router

from matchmaking.api.errors import ErrorOut
from matchmaking.api.schemas import UserOut

router = Router(tags=["auth"])


@router.get("/me", response={200: UserOut, 401: ErrorOut})
def me(request: HttpRequest):
    """The logged-in user."""
    return request.user
