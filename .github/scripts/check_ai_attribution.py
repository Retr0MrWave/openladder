"""Check that AI-assisted pull requests and issues are labelled.

CONTRIBUTING.md#ai-assisted-contributions asks for a Co-authored-by trailer on
every commit an AI tool helped write, and the ai-generated label on every pull
request and issue it helped write. The AI attribution workflows run this:

  check_ai_attribution.py pr PULL.json COMMITS.json
      Exit 1 if the commits or the description credit an AI tool but the pull
      request lacks the label, if the description ticks both AI assistance
      boxes, or if it ticks "No AI tools" while the label is applied or the
      commits credit an AI tool. The files are GitHub REST API responses for
      the pull request and for the comparison of its base branch with its head
      (compare/BASE...HEAD; the pages of `gh api --paginate --slurp` are fine).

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

# The AI tools that commits credit, and how to recognise them in a
# Co-authored-by trailer or a commit author ("Name <email>"). Add new tools here.
# Entries are lowercase, and matching ignores case.
# - An entry with an @ is an email address. It matches that address exactly,
#   also in GitHub's "ID+name@users.noreply.github.com" form. Use the address
#   the tool itself uses, not its vendor's domain, which people work at too.
# - Any other entry is a word or phrase that matches whole words of the name.
#   Only add names that can't be a person's: Claude, Devin and Jules are first
#   names, so match "claude code" or "devin ai" instead.
KNOWN_AI_TOOLS = {
    "Aider": ["noreply@aider.chat", "aider@aider.chat", "(aider)"],
    "Amazon Q": ["amazon q"],
    "Amp": ["amp@ampcode.com"],
    "ChatGPT": ["chatgpt", "gpt"],
    "Claude": [
        "noreply@anthropic.com",
        "claude@anthropic.com",
        "claude[bot]",
        "claude code",
        "claude opus",
        "claude sonnet",
        "claude haiku",
    ],
    "Codex": ["codex"],
    "Cursor": ["cursoragent@cursor.com", "cursor"],
    "Devin": ["devin-ai-integration[bot]", "devin ai"],
    "Gemini": ["gemini"],
    "GitHub Copilot": ["copilot@users.noreply.github.com", "copilot"],
    "Jules": ["google-labs-jules[bot]"],
    "OpenHands": ["openhands@all-hands.dev", "openhands"],
    "Tabnine": ["tabnine"],
    "Warp": ["agent@warp.dev"],
    "Windsurf": ["windsurf", "codeium"],
}

# How the AI assistance checkboxes in .github/pull_request_template.md and the
# issue forms in .github/ISSUE_TEMPLATE/ start. Keep these in sync with them.
PR_NO_AI_BOX = "No AI tools"
PR_AI_BOX = "AI tools were used"
ISSUE_AI_BOX = "An AI tool wrote or substantially shaped this issue"

HELP = "See CONTRIBUTING.md#ai-assisted-contributions."

TRAILER_RE = re.compile(r"^[ \t]*co-authored-by[ \t]*:[ \t]*(\S.*?)[ \t]*$", re.I | re.M)
IDENTITY_RE = re.compile(r"(.*?)\s*<([^<>]*)>$")

# Markdown blocks, as CommonMark reads them at the left margin. Indented by 4
# or more spaces, a line is code (or nested in a list item), so it doesn't count.
CHECKBOX_RE = re.compile(r" {0,3}(?:[-*+]|\d{1,9}[.)])[ \t]+\[([ xX])\][ \t]+(.*)")
# A backtick fence's info string can't contain backticks, so "```code``` text"
# is inline code rather than the start of a code block
FENCE_RE = re.compile(r" {0,3}(?:(`{3,})[^`]*|(~{3,}).*)$")
COMMENT_RE = re.compile(r" {0,3}<!--")


def normalize_newlines(text):
    return (text or "").replace("\r\n", "\n")


def coauthors(message):
    """Return the values of the Co-authored-by trailers in a commit message."""
    return TRAILER_RE.findall(normalize_newlines(message))


def matches(entry, name, email):
    """Return whether a KNOWN_AI_TOOLS entry matches a lowercase name and email."""
    if "@" in entry:
        return email == entry or email.endswith("+" + entry)
    return re.search(rf"(?<![a-z0-9]){re.escape(entry)}(?![a-z0-9])", name) is not None


def ai_tool(identity):
    """Return the AI tool that a "Name <email>" identity belongs to, or None."""
    identity = identity.strip().lower()
    match = IDENTITY_RE.match(identity)
    name, email = (match.group(1), match.group(2).strip()) if match else (identity, identity)
    for tool, entries in KNOWN_AI_TOOLS.items():
        if any(matches(entry, name, email) for entry in entries):
            return tool
    return None


def ai_credits(commits):
    """Describe every author or co-author of the commits that is a known AI tool.

    `commits` are in the shape the REST API's compare and pull request commits
    endpoints return them.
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


def hidden_block_end(lines, start):
    """Return the index after the code block or HTML comment that starts at lines[start].

    Returns None if none starts there, or if it is never closed.
    """
    line = lines[start]
    fence = FENCE_RE.match(line)
    if fence:
        marker = fence.group(1) or fence.group(2)
        # A closing fence uses the same character and is at least as long
        closer = re.compile(rf" {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$")
        for index in range(start + 1, len(lines)):
            if closer.match(lines[index]):
                return index + 1
        return None
    comment = COMMENT_RE.match(line)
    if comment:
        if "-->" in line[comment.end() :]:
            return start + 1
        for index in range(start + 1, len(lines)):
            if "-->" in lines[index]:
                return index + 1
    return None


def visible_lines(text):
    """Return the lines of Markdown text outside fenced code blocks and HTML comments.

    A fence or comment that is never closed hides nothing here, although GitHub
    hides all the text after it, so that a stray one can't hide the AI
    assistance boxes from this check.
    """
    lines = normalize_newlines(text).split("\n")
    visible = []
    index = 0
    while index < len(lines):
        end = hidden_block_end(lines, index)
        if end is None:
            visible.append(lines[index])
            index += 1
        else:
            index = end
    return visible


def checkbox(body, prefix):
    """Return whether the task list item starting with `prefix` is ticked.

    Returns None if there is no such item. HTML comments and fenced code blocks
    are ignored.
    """
    ticks = []
    for line in visible_lines(body):
        item = CHECKBOX_RE.match(line)
        if item and item.group(2).lower().startswith(prefix.lower()):
            ticks.append(item.group(1) != " ")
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


def read_commits(comparison):
    """Return the commits in a compare response, and how many it says there are.

    `comparison` is GET /repos/{owner}/{repo}/compare/{basehead} JSON, or a list
    of its pages.
    """
    pages = comparison if isinstance(comparison, list) else [comparison]
    commits = [item for page in pages for item in page["commits"]]
    total = max((page.get("total_commits", 0) for page in pages), default=0)
    return commits, total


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
    pr.add_argument("commits", help="the comparison of its base and head, as REST API JSON")
    issue = commands.add_parser("issue", help="check whether an issue form ticks the AI box")
    issue.add_argument("event", help="the issues event payload")
    args = parser.parse_args(argv)

    if args.command == "issue":
        print("true" if issue_ticks_ai(load_json(args.event)["issue"].get("body")) else "false")
        return 0

    pull = load_json(args.pull)
    commits, total = read_commits(load_json(args.commits))
    labels = [label["name"] for label in pull.get("labels", [])]

    errors, warnings = check_pull_request(labels, pull.get("body"), commits)
    if total > len(commits):
        # The missing commits could credit an AI tool, so don't pass without them
        errors.append(f"Only {len(commits)} of the {total} commits could be read and checked.")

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
