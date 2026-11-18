# Contributing to OpenLadder

Thanks for helping out! This guide covers how to get set up, how changes get
in, and how to credit AI-assisted work.

## Getting set up

Follow [Getting started](README.md#getting-started) in the README, then install
the git hooks:

```sh
uv run pre-commit install
```

The hooks run ruff and a few file checks on every commit. CI runs the same
checks plus the test suites on every pull request, and a
[smoke test](README.md#smoke-test) that plays a match against the real web
server and matchmaker.

The web server and the matchmaker are separate processes.
`uv run honcho -f Procfile.dev start` runs both. The web server reloads when
the code changes, but the matchmaker doesn't, so restart honcho after changing
it.

## Making a change

1. **Find or open an issue.** Work is tracked in GitHub issues and on the
   project board. For anything bigger than a small fix, comment on the issue
   first so we can agree on an approach. A small fix (a typo, wording,
   styling, a bug fix in one or two files) doesn't need an issue: describe
   what was wrong in the pull request instead.
2. **Branch from `main`** and keep the branch focused on one change.
3. **Write tests** for new behaviour and bug fixes where practical. To test
   time-based logic, move the clock with
   [time-machine](https://time-machine.readthedocs.io/). CI reports coverage in
   the test job's log and summary, without a minimum to reach;
   `uv run pytest --cov --cov-report=term-missing` shows the same report
   locally.
4. **Write clear commits.** Use a short imperative subject line ("Add queue
   timeout setting", not "added stuff"), and explain *why* in the body when it
   isn't obvious.
5. **Open a pull request** that links the issue (`Closes #123`), if there is
   one, and fill in the template. Pull requests are squash-merged, so the PR title becomes the
   commit subject on `main`; write it the same way as a commit subject. The
   squashed commit's message is built from your commit messages, which keeps
   any `Co-authored-by` trailers.

### Changing the API

The frontend's API client is generated from the backend's OpenAPI schema. After
changing anything in `matchmaking/api/`, run `pnpm --dir frontend api:gen` and
commit `frontend/src/lib/api/generated/`. CI fails until you do, and `pnpm check`
then shows what the change breaks in the frontend, so fix that in the same pull
request.

The same applies to dependency PRs that bump `django-ninja`, `pydantic`,
`openapi-typescript` or `openapi-fetch` (Dependabot's `api-schema` and
`api-client` groups): when CI's drift check fails on one, check out its branch,
run `pnpm --dir frontend api:gen`, review the diff and push the result to the
PR.

Never edit the generated files by hand, not even to resolve a merge conflict:
rebase and regenerate them.

### Live updates

Open pages hear about changes over a WebSocket
([docs/live-updates.md](docs/live-updates.md)). Code that changes what
`GET /api/v1/matchmaking/status` or `GET /api/v1/matches/{match_id}` answers
calls `matchmaking.live.notify_matchmaking()` or `notify_match()` after its
writes, in the same transaction, with the users whose pages show it. A
forgotten call doesn't break anything, since pages poll as well, but the
change shows up up to 30 seconds late. The live-updates messages are part of
the API schema: after changing `matchmaking/live/events.py`, run
`pnpm --dir frontend api:gen` too.

### Code style

- Python is formatted and linted with [ruff](https://docs.astral.sh/ruff/).
  Don't add `per-file-ignores` to `pyproject.toml`; fix the code instead.
- Commit model changes together with their migrations
  (`uv run manage.py makemigrations`).
- Never commit secrets, `.env` files or databases.

If you make a purely mechanical change across many files (such as
reformatting), put it in its own commit and add that commit's hash to
[`.git-blame-ignore-revs`](.git-blame-ignore-revs), so `git blame` keeps
crediting the people who wrote each line.

## AI-assisted contributions

AI tools are welcome, but their output must always be clearly credited. These
rules apply whichever tool you use, whether it's a chat assistant, an editor
autocomplete or an autonomous coding agent.

**Commits.** If an AI tool wrote or substantially shaped any part of a
commit, add a `Co-authored-by:` trailer for it at the end of the commit
message. Name the tool or model and use the email address its vendor provides
for this; many tools add the trailer for you. For example:

```text
Add queue timeout setting

Co-authored-by: Claude Opus 5.5 <noreply@anthropic.com>
```

**Pull requests and issues.** If an AI tool wrote or substantially shaped a
pull request or issue (its code or its text):

- add the `ai-generated` label, and
- end the description with a line naming the tool, for example
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)` or
  `Generated with <tool name>`.

**Automated checks.** The *AI attribution* check fails a pull request that
lacks the `ai-generated` label while a commit's `Co-authored-by` trailer (or
author) is a known AI tool, or while the description ticks "AI tools were
used". It also fails if the description ticks both boxes, or ticks "No AI
tools" while the label is applied or a commit credits an AI tool, and it warns
if neither box is ticked. Issues whose form ticks the AI assistance box get the
label automatically. The known tools
are listed in
[`.github/scripts/check_ai_attribution.py`](.github/scripts/check_ai_attribution.py);
if yours is missing, add its trailer's email address or name there and run
`uv run pytest .github/scripts`.

**No transcript links.** Don't link to AI chat logs, session transcripts or
shared conversations anywhere in the repository, commits, issues or pull
requests. If some of the reasoning matters, summarise it in your own words.

**You are responsible for what you submit.** Review and test AI-generated
changes as carefully as your own, make sure you can explain them, and only
submit code you have the right to contribute under this project's license.

## Licensing

OpenLadder is licensed under the
[GNU Affero General Public License v3.0 or later](LICENSE). By contributing,
you agree that your contributions will be licensed under the same terms.
