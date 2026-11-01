# Ratings

How OpenLadder rates players, shows their ratings and uses them to make fair
matches. The code lives in `matchmaking/matchmaker.py` (rating updates and
matchmaking) and `matchmaking/ratings.py` (what players see).

## The model

Ratings come from [openskill](https://github.com/vivekjoshy/openskill.py), an
MIT-licensed implementation of Weng and Lin's Bayesian rating models
([JMLR 2011](https://www.jmlr.org/papers/v12/weng11a.html)). OpenLadder uses its
Plackett–Luce model, which handles any number of teams of any size, full
rankings and ties.

- Each player has one rating per game: `mu`, the most likely skill, and
  `sigma`, how uncertain that is. A new player starts at mu 25, sigma 25/3.
- A team's skill is the sum of its players' skills.
- When a match concludes, `update_ratings` passes the teams and their scores
  to the model. The higher score wins, and equal scores are a tie. Only the
  order of the scores counts, not the margin: 11–10 and 11–0 rate the same.
- It stores the new `mu` and `sigma` on the player's `Rating`, and the change
  on their `Score`: `rating_after`, `rating_delta`, `sigma_before` and
  `sigma_after`.

openskill is pinned to an exact version, and tests compare its results for
1v1, ties, three teams and uneven teams with fixed values. Its tie handling has
changed between releases and may change again, so upgrade it on purpose and
update those values only after checking what changed. The model's options are
set once, where `MODEL` is created: some options passed to a single `rate()`
call change the model for good, and others are ignored.

## What players see

Players see one number per game, a conservative Elo-like rating:

```
rating = round(1500 + 24 × (mu − 3 × sigma))
```

`mu − 3 × sigma` is a skill the player very likely has at least. A new player
shows 1500. Leaderboards are ordered by it, not by `mu`, so a couple of lucky
wins can't put a newcomer at the top.

Because sigma shrinks with every match, the number rises while a player's
results settle, even when their skill hasn't changed: after 10 even 1v1 matches
an average player shows about 1650. Treat the first matches as placement
matches.

A rating change is the difference between the displayed ratings before and
after the match, so the changes add up to the rating.

The old Django pages still show `floor(mu × 100)` until they are removed.

### Provisional players

A rating whose sigma is above `PROVISIONAL_SIGMA` (6.25, three quarters of a
new player's) is provisional. Provisional players are listed on leaderboards,
after the established ones, but not ranked.

The threshold is set so that a typical player is established after about 10
matches. How many it takes depends on the format, because a team's result says
less about each of its players. With every match even:

| Format | Against players as new as them | Against established players (sigma 3) |
|---|---|---|
| 1v1 | 10 | 6 |
| 1v1v1 | 12 | 6 |
| 1v1v1v1 | 15 | 5 |
| 2v2 | 17 | 7 |
| 3v3 | 23 | 8 |

openskill shrinks sigma more slowly than TrueSkill, which OpenLadder used
before: reaching a sigma of 4 would take a 1v1 player 32 even matches.

## Fair matches

### Fairness

A match's fairness is the number of teams times the weakest team's chance of
winning, from openskill's `predict_win`. It is between 0 and 1: 1 means every
team is equally likely to win. With two teams it equals `1 − |p₀ − p₁|`.

### How long players wait

A match starts once every player in it has queued for at least

```
(1 − fairness)² × 60 s
```

so a perfectly fair match starts at once, and any match starts after a minute.

| Fairness | Wait |
|---|---|
| 1.0 | 0 s |
| 0.8 | 2.4 s |
| 0.6 | 9.6 s |
| 0.4 | 21.6 s |
| 0.2 | 38.4 s |
| 0 | 60 s |

The square makes this close to the old rule, `(1 − TrueSkill quality) × 60 s`,
for settled players. Two 1v1 players with sigma 2, for example:

| Skill gap (mu) | Favourite's chance | Old wait | New wait |
|---|---|---|---|
| 0 | 50% | 5.9 s | 0 s |
| 2 | 62% | 8.4 s | 3.5 s |
| 6 | 82% | 24.5 s | 24.7 s |
| 10 | 94% | 43.2 s | 45.8 s |

### New against new counts as fair

TrueSkill's quality score also penalised uncertainty, so two brand-new players
always waited at least 33 seconds, even for each other. The new rule has no
such penalty: two new players are equally likely to win, so their match is
perfectly fair and starts at once. We chose this because:

- Waiting doesn't make a rating more certain; only playing does. On a small
  ladder the penalty mostly delayed the same match, and players who give up
  waiting never get rated at all.
- Uncertainty already counts where it should: the less certain the ratings,
  the closer to even `predict_win` makes a match, so new players can be placed
  against a wider range of opponents, and their large sigma lets their rating
  move quickly to where it belongs.
- Provisional players aren't ranked, so an early mismatch doesn't distort the
  leaderboard.

The cost is that a match between uncertain ratings can turn out lopsided.
That is the same risk any placement match has.

### Forming teams

Every 2 seconds the matchmaker looks at each queue's active players:

1. It sorts them by `mu` (and by how long they have waited, for equal ones).
2. It takes each run of consecutive players as large as the format needs, and
   tries every way to split it into the format's teams. Teams of the same size
   are interchangeable, so "2,2" and "1,2" have 3 splits each, and "1,1,1" has
   one.
3. Of the splits that their players have waited long enough for, it starts
   the fairest one.

The number of splits grows quickly with team size ("5,5" has 126, "11,11" has
352,716), so very large formats would need a cheaper search. The search runs
inside the transaction that starts the match, and on SQLite that transaction
holds the database's write lock: every other write (joining a queue, a
heartbeat, a score report) waits for it, and fails after 5 seconds. With 20
players queueing, "5,5" takes tens of milliseconds, but "8,8" takes most of a
second, and "11,11" with 22 players takes longer than those 5 seconds.

## Uneven teams: the handicap

Because a team's skill is the sum of its players', the model assumes that two
players are much stronger than one. With three new players, the single player
in "1,2" has a 5.4% chance to win; with three equally skilled established
players, almost none. Whether that's true depends on the sport.

So each uneven format learns its own handicap. A `FormatHandicap` is a
pseudo-player that plays for every team smaller than the format's largest:

- There is one per game, format and smaller team size. A format's team sizes
  are sorted, so "1,2" and "2,1" queues of a game share one, and "1,2,3" has
  one for teams of 1 and one for teams of 2.
- It starts at mu 0, which adds nothing to the team's skill, with a new
  player's sigma, and it is rated after each match like the team's players.
  If single players win more often than the sum of skills predicts, its mu
  rises: to about one player's skill if a single player is really as strong
  as two.
- When it plays for several teams in one match, as in "1,1,2", each team's
  part of the result counts: the changes add up.
- Matchmaking includes it. Until it has learned anything, three new players in
  "1,2" make a match with fairness 0.16, which starts after about 43 seconds.

Handicaps are shown read-only in the admin. Deleting one starts that format
over. The replay command below recomputes them too.

## Games where a lower score wins

For games like golf, turn on the game's **Lower score wins** setting in the
admin. Players still report the actual scores; the scores are negated before
rating, so the lowest one wins, and equal scores are still a tie.

## Recomputing ratings

```sh
uv run manage.py recompute_ratings --dry-run       # show what would change
uv run manage.py recompute_ratings                 # every game
uv run manage.py recompute_ratings --game 3        # one game
```

For each game, the command:

1. resets every rating to a new player's, every handicap to a new one, and
   clears the rating values stored on every `Score`;
2. replays the concluded matches whose scores are all reported and confirmed,
   in the order they concluded (by creation time for matches concluded before
   that time was stored, then by id), through the same `update_ratings` that
   concluding a match uses;
3. prints each displayed rating that changes.

It runs in one transaction, so it saves everything or nothing, and
`--dry-run` rolls it back after printing. Running it again gives the same
ratings.

**Stop the matchmaker before running it**, and preferably the site: the
replay holds one long transaction, and matches made or concluded in the
meantime would wait for it, or fail on SQLite.

It is also how existing data moves to the current model. Older ratings came
from TrueSkill (and matches of three or more teams were rated with the wrong
placings), and older `Score` rows have no sigmas, so their rating changes
can't be shown. Run it once after upgrading.

## Legal notes

This is not legal advice. The patent dates are estimates from Google Patents.

- **No partial-play weights.** openskill's `rate()` accepts a weight per
  player, which could scale updates by how long each player took part. Don't
  use it for that without legal advice: Microsoft's US 8,538,910, in force
  until about April 2029, claims rating updates that use the time a player
  took part for less than the whole game.
- **No cross-game seeding.** Don't start a player's rating in one game from
  their ratings in other games: Microsoft's US 8,175,726, in force until about
  July 2027, covers that, and the related US 10,449,458 (matching by skill
  across titles) runs until about 2037. Every game's ratings start from the
  same prior.
- "TrueSkill" is a Microsoft trademark. OpenLadder's ratings use neither the
  name nor the `trueskill` package, and openskill's Weng–Lin algorithm is a
  different one. This page names TrueSkill only to compare with the rating
  system OpenLadder used before.
