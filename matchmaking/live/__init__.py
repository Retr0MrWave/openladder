"""
Live updates: one WebSocket per browser tab, at /ws/v1/live, that tells the
app when to fetch something again (docs/live-updates.md).

Every change to what `GET /api/v1/matchmaking/status` or
`GET /api/v1/matches/{match_id}` answers calls `notify_matchmaking()` or
`notify_match()` after its writes, in the same transaction. The app polls
anyway, so a forgotten call only delays an update, but by up to 30 seconds.
"""

from matchmaking.live.publish import (
    notify_match,
    notify_matchmaking,
    notify_session_ended,
    user_group,
)

__all__ = ["notify_match", "notify_matchmaking", "notify_session_ended", "user_group"]
