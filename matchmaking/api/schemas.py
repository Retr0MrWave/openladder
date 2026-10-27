"""Schemas shared by several API modules."""

from enum import StrEnum

from ninja import Field, Schema


class UserOut(Schema):
    id: int
    username: str


class GameRefOut(Schema):
    id: int
    name: str


class QueueRefOut(Schema):
    id: int
    name: str
    game: GameRefOut


class MatchStatus(StrEnum):
    awaiting_scores = "awaiting_scores"  # at least one team's score is missing
    awaiting_confirmation = "awaiting_confirmation"  # every score is set, not concluded
    concluded = "concluded"


class PageQuery(Schema):
    """Which page of a list to return. Subclasses may change the `page_size` default."""

    # No upper bound: paginate() never queries past the last row
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


class PageMeta(Schema):
    """The base of every `*PageOut` schema, which adds `items`."""

    count: int  # total number of items
    page: int
    page_size: int
    num_pages: int  # at least 1, even without items
