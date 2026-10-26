from django.http import HttpRequest
from ninja import Router, Schema

from matchmaking.api.errors import ErrorOut

router = Router(tags=["auth"])


class UserOut(Schema):
    id: int
    username: str


@router.get("/me", response={200: UserOut, 401: ErrorOut})
def me(request: HttpRequest):
    """The logged-in user."""
    return request.user
