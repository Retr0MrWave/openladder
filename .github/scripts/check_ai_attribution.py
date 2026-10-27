"""Check that AI-assisted pull requests and issues are labelled.

CONTRIBUTING.md#ai-assisted-contributions asks for a Co-authored-by trailer on
every commit an AI tool helped write, and the ai-generated label on every pull
request and issue it helped write. The AI attribution workflows run this:

  check_ai_attribution.py pr PULL.json COMMITS.json
      Exit 1 if the commits or the description credit an AI tool but the pull
      request lacks the label, or if the description says no AI tools were
      used but the label or the commits say otherwise. The files are GitHub
      REST API responses for the pull request and its commits
      (`gh api --paginate --slurp` is fine).

  check_ai_attribution.py issue EVENT.json
      Print "true" if the issue form's AI assistance box is ticked in the
      issues event payload, otherwise "false".

It runs on the GitHub runner's system Python, so it only uses the standard
library.
"""

import argparse
import json
import os
import re
import sys

LABEL = "ai-generated"

# Identities that AI tools use in Co-authored-by trailers or as commit authors.
# An entry matches when it appears anywhere in "Name <email>", ignoring case, so
# keep entries lowercase and specific to the tool (an email address or a bot
# account rather than a plain name). Add new tools here.
KNOWN_AI_IDENTITIES = {
    "noreply@anthropic.com": "Claude",
    "claude[bot]": "Claude",
    "+copilot@users.noreply.github.com": "GitHub Copilot",
    "cursoragent@cursor.com": "Cursor",
    "@aider.chat": "Aider",
    "(aider)": "Aider",  # aider can append this to the author's name instead
    "devin-ai-integration[bot]": "Devin",
    "google-labs-jules[bot]": "Jules",
    "openhands@all-hands.dev": "OpenHands",
    "@ampcode.com": "Amp",
    "agent@warp.dev": "Warp",
}

# How the AI assistance checkboxes in .github/pull_request_template.md and the
# issue forms in .github/ISSUE_TEMPLATE/ start. Keep these in sync with them.
PR_NO_AI_BOX = "No AI tools"
PR_AI_BOX = "AI tools were used"
ISSUE_AI_BOX = "An AI tool wrote or substantially shaped this issue"

HELP = "See CONTRIBUTING.md#ai-assisted-contributions."

TRAILER_RE = re.compile(r"^[ \t]*co-authored-by[ \t]*:[ \t]*(\S.*?)[ \t]*$", re.I | re.M)
CHECKBOX_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[([ xX])\][ \t]+(.*)$", re.M)
COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
CODE_BLOCK_RE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?(?:^[ \t]*\1[ \t]*$|\Z)", re.M | re.S)


def normalize_newlines(text):
    return (text or "").replace("\r\n", "\n")


def coauthors(message):
    """Return the values of the Co-authored-by trailers in a commit message."""
    return TRAILER_RE.findall(normalize_newlines(message))


def ai_tool(identity):
    """Return the AI tool that a "Name <email>" identity belongs to, or None."""
    identity = identity.lower()
    for pattern, tool in KNOWN_AI_IDENTITIES.items():
        if pattern in identity:
            return tool
    return None


def ai_credits(commits):
    """Describe every author or co-author of the commits that is a known AI tool.

    `commits` are in the shape GET /repos/{owner}/{repo}/pulls/{number}/commits
    returns them.
    """
    credits = []
    for item in commits:
        sha = item["sha"][:7]
        author = item["commit"].get("author") or {}
        identities = [("author", f"{author.get('name', '')} <{author.get('email', '')}>")]
        identities += [("co-author", value) for value in coauthors(item["commit"]["message"])]
        for role, identity in identities:
            tool = ai_tool(identity)
            if tool:
                credits.append(f"{sha}: {role} {identity} ({tool})")
    return credits


def checkbox(body, prefix):
    """Return whether the task list item starting with `prefix` is ticked.

    Returns None if there is no such item. HTML comments and fenced code blocks
    are ignored.
    """
    text = CODE_BLOCK_RE.sub("", COMMENT_RE.sub("", normalize_newlines(body)))
    ticks = [
        mark != " "
        for mark, label in CHECKBOX_RE.findall(text)
        if label.lower().startswith(prefix.lower())
    ]
    return any(ticks) if ticks else None


def check_pull_request(labels, body, commits):
    """Return the (errors, warnings) for a pull request's AI attribution."""
    labelled = LABEL in {label.lower() for label in labels}
    no_ai = checkbox(body, PR_NO_AI_BOX)
    ai_used = checkbox(body, PR_AI_BOX)
    errors = []
    warnings = []

    credits = ai_credits(commits)
    if credits and not labelled:
        errors.append(
            f"These commits credit an AI tool, so the pull request needs the `{LABEL}` label:\n"
            + "\n".join(f"  {credit}" for credit in credits)
        )

    if no_ai and ai_used:
        errors.append("The description ticks both AI assistance boxes. Tick only one.")
    elif ai_used and not labelled:
        errors.append(
            f'The description ticks "{PR_AI_BOX}", so the pull request needs the `{LABEL}` label.'
        )
    elif no_ai and credits:
        errors.append(
            f'The description ticks "{PR_NO_AI_BOX}", but commits credit an AI tool. '
            f'Tick "{PR_AI_BOX}" instead.'
        )
    elif no_ai and labelled:
        errors.append(
            f'The pull request has the `{LABEL}` label, but the description ticks "{PR_NO_AI_BOX}". '
            f'Tick "{PR_AI_BOX}" instead, or remove the label if no AI tools were used.'
        )
    elif not no_ai and not ai_used and (no_ai, ai_used) != (None, None):
        warnings.append("The description doesn't tick an AI assistance box. Tick one.")

    return errors, warnings


def issue_ticks_ai(body):
    """Return whether an issue form's AI assistance box is ticked."""
    return bool(checkbox(body, ISSUE_AI_BOX))


def report(level, message):
    """Print a message, as an annotation when running in GitHub Actions."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # Workflow commands take a single line, so escape the newlines.
        escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::{level} title=AI attribution::{escaped}")
    else:
        print(f"{level}: {message}")


def load_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    pr = commands.add_parser("pr", help="check a pull request")
    pr.add_argument("pull", help="the pull request, as JSON from the REST API")
    pr.add_argument("commits", help="its commits, as JSON from the REST API")
    issue = commands.add_parser("issue", help="check whether an issue form ticks the AI box")
    issue.add_argument("event", help="the issues event payload")
    args = parser.parse_args(argv)

    if args.command == "issue":
        print("true" if issue_ticks_ai(load_json(args.event)["issue"].get("body")) else "false")
        return 0

    pull = load_json(args.pull)
    commits = load_json(args.commits)
    if commits and all(isinstance(page, list) for page in commits):
        # `gh api --paginate --slurp` wraps each page in a list
        commits = [item for page in commits for item in page]
    labels = [label["name"] for label in pull.get("labels", [])]

    errors, warnings = check_pull_request(labels, pull.get("body"), commits)
    total = pull.get("commits", len(commits))
    if total > len(commits):
        # The REST API lists at most 250 commits
        warnings.append(f"Only the first {len(commits)} of {total} commits were checked.")

    for error in errors:
        report("error", f"{error}\n{HELP}")
    for warning in warnings:
        report("warning", warning)
    if errors:
        return 1
    plural = "" if len(commits) == 1 else "s"
    print(f"AI attribution is consistent ({len(commits)} commit{plural} checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
