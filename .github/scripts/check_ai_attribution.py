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
# - "name@example.com" matches that email address, also in GitHub's
#   "ID+name@users.noreply.github.com" form.
# - "@example.com" matches every address at that domain in a Co-authored-by
#   trailer. Use it only for a vendor whose tools commit from several addresses
#   there, since it also matches the vendor's staff. For that reason it doesn't
#   match a commit's author, so also list the tools' own addresses.
# - "name[bot]" is a GitHub App. It matches that name or the app's address.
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
        "@anthropic.com",
        "claude[bot]",
        "claude code",
        "claude opus",
        "claude sonnet",
        "claude haiku",
    ],
    "Codex": ["chatgpt-codex-connector[bot]", "codex"],
    "Cursor": ["cursoragent@cursor.com", "cursor"],
    "DeepSeek": ["deepseek"],
    "Devin": ["devin-ai-integration[bot]", "devin ai"],
    "Gemini": ["gemini-code-assist[bot]", "gemini"],
    "GitHub Copilot": ["copilot@users.noreply.github.com", "copilot"],
    "Grok": ["grok"],
    "Jules": ["google-labs-jules[bot]"],
    "OpenAI": ["@openai.com", "openai"],
    "OpenHands": ["openhands@all-hands.dev", "openhands"],
    "Qwen": ["qwen"],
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

# Markdown blocks as CommonMark starts them, matched after a line's indentation.
# GitHub adds task list items, which start with a box: "- [x] text".
LIST_ITEM_RE = re.compile(r"(?:[-*+]|(\d{1,9})[.)])(?= |$)")
TASK_RE = re.compile(r"\[([ xX])\] +(.*)")
# A backtick fence's info string can't contain backticks, so "```code``` text"
# is inline code rather than the start of a code block
FENCE_RE = re.compile(r"(`{3,})[^`]*$|(~{3,})")
THEMATIC_BREAK_RE = re.compile(r"(?:(?:\* *){3,}|(?:- *){3,}|(?:_ *){3,})$")
HEADING_RE = re.compile(r"#{1,6}(?: |$)")
# A task list item anywhere in a line, for boxes that GitHub doesn't show
LOOSE_TASK_RE = re.compile(r"(?<![^\s>])(?:[-*+]|\d{1,9}[.)])[ \t]+\[([ xX])\][ \t]+(.*)")


def normalize_newlines(text):
    return (text or "").replace("\r\n", "\n")


def coauthors(message):
    """Return the values of the Co-authored-by trailers in a commit message."""
    return TRAILER_RE.findall(normalize_newlines(message))


def matches(entry, name, email, author=False):
    """Return whether a KNOWN_AI_TOOLS entry matches a lowercase name and email.

    `author` is whether they are a commit's author rather than a co-author.
    """
    if entry.startswith("@"):
        return not author and email.endswith(entry)
    if entry.endswith("[bot]") and matches(f"{entry}@users.noreply.github.com", name, email):
        return True
    if "@" in entry:
        return email == entry or email.endswith("+" + entry)
    return re.search(rf"(?<![a-z0-9]){re.escape(entry)}(?![a-z0-9])", name) is not None


def ai_tool(identity, author=False):
    """Return the AI tool that a "Name <email>" identity belongs to, or None.

    `author` is whether the identity is a commit's author rather than a co-author.
    """
    identity = identity.strip().lower()
    match = IDENTITY_RE.match(identity)
    name, email = (match.group(1), match.group(2).strip()) if match else (identity, identity)
    for tool, entries in KNOWN_AI_TOOLS.items():
        if any(matches(entry, name, email, author) for entry in entries):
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
            tool = ai_tool(identity, author=role == "author")
            if tool:
                credits.append(f"{sha}: {role} {identity} ({tool})")
    return credits


def indentation(line):
    """Split a line, with its tabs expanded, into its indentation and the rest."""
    rest = line.lstrip(" ")
    return len(line) - len(rest), rest


def starts_block(rest):
    """Return whether a line, without its indentation, starts a block that isn't a paragraph."""
    return bool(
        LIST_ITEM_RE.match(rest)
        or FENCE_RE.match(rest)
        or THEMATIC_BREAK_RE.match(rest)
        or HEADING_RE.match(rest)
        or rest.startswith(("<!--", ">"))
    )


def code_block_end(lines, start, column, fence):
    """Return the index after a fenced code block whose content starts at lines[start].

    `column` is where the content of the list item that holds it starts, or 0.
    Returns None if the code block is never closed.
    """
    # A closing fence uses the same character and is at least as long
    closing = re.compile(rf"{re.escape(fence[0])}{{{len(fence)},}} *$")
    for index in range(start, len(lines)):
        indent, rest = indentation(lines[index])
        if rest and indent < column:
            return index  # the list item ends, and the code block with it
        if indent - column < 4 and closing.match(rest):
            return index + 1
    return None


def comment_end(lines, start):
    """Return the index after an HTML comment that starts at lines[start], or None.

    GitHub passes the comment on as HTML, which hides everything up to "-->",
    even past the end of the list item that holds it.
    """
    for index in range(start, len(lines)):
        if "-->" in lines[index]:
            return index + 1
    return None


def task_items(text):
    """Return (ticked, text) for each task list item that GitHub shows in Markdown text.

    This follows CommonMark where task list items can hide: in list items, code
    blocks and HTML comments. It reads block quotes as paragraphs, so it misses
    the items GitHub shows in them, and other HTML as text, so it may find items
    GitHub hides there. A fence or comment that is never closed hides nothing
    here, although GitHub hides all the text after it, so that a stray one can't
    hide the AI assistance boxes.
    """
    lines = normalize_newlines(text).expandtabs(4).split("\n")
    items = []
    columns = []  # where the content of each open list item starts, innermost last
    paragraph = False  # whether the last line was paragraph text, which can continue
    quoted = False  # whether that paragraph is in a block quote
    index = 0
    while index < len(lines):
        indent, rest = indentation(lines[index])
        index += 1
        if not rest:
            paragraph = quoted = False
            continue
        if columns and indent < columns[-1]:
            parent = max([0] + [column for column in columns if column <= indent])
            if paragraph and (indent - parent >= 4 or not starts_block(rest)):
                continue  # the text lazily continues a list item's paragraph
            while columns and indent < columns[-1]:
                columns.pop()
            paragraph = quoted = False
        column = columns[-1] if columns else 0

        # List items, maybe several on one line ("- 1. text")
        new_item = False
        while indent - column < 4 and not THEMATIC_BREAK_RE.match(rest):
            marker = LIST_ITEM_RE.match(rest)
            after = rest[marker.end() :] if marker else ""
            content = after.lstrip(" ")
            # Only a bullet or "1." with text after it can interrupt a paragraph,
            # unless the paragraph is in a block quote, which a list item ends
            if not marker or (
                paragraph and not quoted and not (content and int(marker.group(1) or 1) == 1)
            ):
                break
            gap = len(after) - len(content)
            # Content indented 5 or more spaces is code that starts 1 space after the marker
            column = indent + marker.end() + (gap if content and gap <= 4 else 1)
            columns.append(column)
            indent, rest = indent + marker.end() + gap, content
            paragraph = quoted = False
            new_item = True
        if not rest or indent - column >= 4:
            continue  # an empty list item, code, or text that continues a paragraph

        fence = FENCE_RE.match(rest)
        if fence:
            end = code_block_end(lines, index, column, fence.group(1) or fence.group(2))
        else:
            end = comment_end(lines, index - 1) if rest.startswith("<!--") else None
        if end is not None:
            index = end
            paragraph = quoted = False
            continue

        task = TASK_RE.match(rest) if new_item else None
        if task:
            items.append((task.group(1) != " ", task.group(2)))
        paragraph = not (THEMATIC_BREAK_RE.match(rest) or HEADING_RE.match(rest))
        quoted = paragraph and (rest.startswith(">") or (quoted and not new_item))
    return items


def read_box(body, prefix):
    """Return whether the task list item starting with `prefix` is ticked, and whether
    it was found outside code blocks, comments and block quotes.

    The first is None if there is no such item. If there is none outside them,
    an item in a code block, comment or block quote counts, so that hiding the
    AI assistance boxes, or Markdown that this script reads differently, can't
    skip the check.
    """

    def ticks(items):
        return [ticked for ticked, text in items if text.lower().startswith(prefix.lower())]

    shown = ticks(task_items(body))
    if shown:
        return any(shown), True
    found = LOOSE_TASK_RE.finditer(normalize_newlines(body))
    hidden = ticks((item.group(1) != " ", item.group(2)) for item in found)
    return (any(hidden) if hidden else None), False


def checkbox(body, prefix):
    """Return whether the task list item starting with `prefix` is ticked, or None."""
    return read_box(body, prefix)[0]


def check_pull_request(labels, body, commits):
    """Return the (errors, warnings) for a pull request's AI attribution."""
    labelled = LABEL in {label.lower() for label in labels}
    no_ai, no_ai_shown = read_box(body, PR_NO_AI_BOX)
    ai_used, ai_used_shown = read_box(body, PR_AI_BOX)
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

    if no_ai is None and ai_used is None:
        warnings.append(
            "The description has no AI assistance boxes, so only the commits were checked. "
            "Add them from the pull request template."
        )
    elif not no_ai and not ai_used:
        warnings.append("The description doesn't tick an AI assistance box. Tick one.")
    if (no_ai is not None and not no_ai_shown) or (ai_used is not None and not ai_used_shown):
        # GitHub hides boxes in code blocks and comments, but not in block quotes
        warnings.append(
            "The AI assistance boxes were only found in a code block, comment or block "
            "quote. They were checked anyway, but move them out of it, as in the template."
        )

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
