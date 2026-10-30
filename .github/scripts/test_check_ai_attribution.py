import json
from pathlib import Path

import check_ai_attribution as check
import pytest

GITHUB_DIR = Path(__file__).resolve().parent.parent

CLAUDE = "Claude Opus 5.5 <noreply@anthropic.com>"
HUMAN = "Ada Lovelace <ada@example.com>"

PR_TEMPLATE_SECTION = """\
## AI assistance

<!-- See CONTRIBUTING.md#ai-assisted-contributions. Tick one. -->

- [{no_ai}] No AI tools wrote or substantially shaped this pull request.
- [{ai_used}] AI tools were used: the commits have `Co-authored-by` trailers, the \
`ai-generated` label is applied, and this description ends with a "Generated with <tool>" line.
"""


def pr_body(no_ai=" ", ai_used=" "):
    return "## Summary\n\nCloses #1.\n\n" + PR_TEMPLATE_SECTION.format(no_ai=no_ai, ai_used=ai_used)


def commit(message="Fix a thing", author=HUMAN, sha="0123456789abcdef"):
    """A commit as GET /repos/{owner}/{repo}/compare/{basehead} lists it."""
    name, email = author.removesuffix(">").split(" <")
    return {"sha": sha, "commit": {"message": message, "author": {"name": name, "email": email}}}


def ai_commit(trailer=f"Co-authored-by: {CLAUDE}"):
    return commit(f"Add a feature\n\nExplain why.\n\n{trailer}\n")


# Co-authored-by trailers


def test_coauthors_reads_every_trailer():
    message = f"Subject\n\nBody.\n\nCo-authored-by: {HUMAN}\nCo-authored-by: {CLAUDE}\n"
    assert check.coauthors(message) == [HUMAN, CLAUDE]


@pytest.mark.parametrize(
    "line",
    [
        f"Co-authored-by: {CLAUDE}",
        f"Co-Authored-By: {CLAUDE}",
        f"co-authored-by: {CLAUDE}",
        f"CO-AUTHORED-BY:{CLAUDE}",
        f"  Co-authored-by :  {CLAUDE}  ",
    ],
)
def test_coauthors_ignores_case_and_spacing_in_the_key(line):
    assert check.coauthors(f"Subject\n\n{line}") == [CLAUDE]


def test_coauthors_handles_windows_line_endings():
    assert check.coauthors(f"Subject\r\n\r\nCo-authored-by: {CLAUDE}\r\n") == [CLAUDE]


@pytest.mark.parametrize(
    "message",
    [
        "Subject\n\nNo trailers here.",
        f"Subject\n\nSigned-off-by: {HUMAN}",
        f"Subject\n\nSee the Co-authored-by: {CLAUDE} example.",
        "Subject\n\nCo-authored-by:",
    ],
)
def test_coauthors_ignores_other_lines(message):
    assert check.coauthors(message) == []


# Known AI tools


@pytest.mark.parametrize(
    ("identity", "tool"),
    [
        # By email address
        (CLAUDE, "Claude"),
        ("Someone <NoReply@Anthropic.com>", "Claude"),
        ("Claude <claude@anthropic.com>", "Claude"),
        ("Someone <175728472+Copilot@users.noreply.github.com>", "GitHub Copilot"),
        ("Someone <copilot@users.noreply.github.com>", "GitHub Copilot"),
        ("Someone <cursoragent@cursor.com>", "Cursor"),
        ("aider (gpt-4o) <noreply@aider.chat>", "Aider"),
        ("aider (ollama_chat/qwen3-coder:30b) <aider@aider.chat>", "Aider"),
        ("Someone <openhands@all-hands.dev>", "OpenHands"),
        ("Amp <amp@ampcode.com>", "Amp"),
        ("Warp <agent@warp.dev>", "Warp"),
        # Any address at a vendor whose tools commit from several
        ("Ann <ann@anthropic.com>", "Claude"),
        ("Someone <codex@openai.com>", "OpenAI"),
        # A bot's GitHub address, whatever the name
        ("Someone <176961590+gemini-code-assist[bot]@users.noreply.github.com>", "Gemini"),
        ("Someone <devin-ai-integration[bot]@users.noreply.github.com>", "Devin"),
        ("Someone <161369871+google-labs-jules[bot]@users.noreply.github.com>", "Jules"),
        ("Someone <199175422+chatgpt-codex-connector[bot]@users.noreply.github.com>", "Codex"),
        # By name, whatever the email address
        ("Claude Code <claude@example.com>", "Claude"),
        ("Claude Sonnet 4.5 <claude@example.com>", "Claude"),
        ("claude[bot] <209825114+claude[bot]@users.noreply.github.com>", "Claude"),
        ("GitHub Copilot <copilot@github.com>", "GitHub Copilot"),
        ("Copilot <noreply@github.com>", "GitHub Copilot"),
        (
            "copilot-swe-agent[bot] <198982749+Copilot@users.noreply.github.com>",
            "GitHub Copilot",
        ),
        ("Cursor <noreply@cursor.com>", "Cursor"),
        ("Cursor Agent <cursoragent@cursor.com>", "Cursor"),
        ("ChatGPT <noreply@openai.com>", "ChatGPT"),
        ("GPT-5 <noreply@openai.com>", "ChatGPT"),
        ("Codex <codex@openai.com>", "Codex"),
        ("Gemini <gemini@google.com>", "Gemini"),
        (
            "gemini-code-assist[bot] <176961590+gemini-code-assist[bot]@users.noreply.github.com>",
            "Gemini",
        ),
        ("Windsurf <noreply@windsurf.com>", "Windsurf"),
        ("Ada Lovelace (aider) <ada@example.com>", "Aider"),
        ("Devin AI <158243242+devin-ai-integration[bot]@users.noreply.github.com>", "Devin"),
        (
            "devin-ai-integration[bot] <158243242+devin-ai-integration[bot]@users.noreply.github.com>",
            "Devin",
        ),
        (
            "google-labs-jules[bot] <161369871+google-labs-jules[bot]@users.noreply.github.com>",
            "Jules",
        ),
        ("OpenHands <openhands@example.com>", "OpenHands"),
        ("Amazon Q Developer <q@example.com>", "Amazon Q"),
        ("OpenAI <bot@example.com>", "OpenAI"),
        ("Qwen-Coder <qwen-coder@example.com>", "Qwen"),
        ("DeepSeek V3 <bot@example.com>", "DeepSeek"),
        ("Grok 4 <bot@example.com>", "Grok"),
        # A bare name or address, without the usual "Name <email>"
        ("Copilot", "GitHub Copilot"),
        ("noreply@anthropic.com", "Claude"),
    ],
)
def test_ai_tool_recognises_known_tools(identity, tool):
    assert check.ai_tool(identity) == tool


@pytest.mark.parametrize(
    "identity",
    [
        HUMAN,
        # People who share a first name with a tool
        "Claude Monet <claude@example.com>",
        "Claude <claude@example.com>",
        "Devin Smith <devin@example.com>",
        "Jules Verne <jules@example.com>",
        # Names and addresses that only contain a tool's
        "Ada <12345+copilotfan@users.noreply.github.com>",
        "Ada Copilotfan <ada@example.com>",
        "Ada <ada.cursor@example.com>",
        "Ada <ada+copilot@example.com>",
        "Ada <ada@notanthropic.com>",
        "Ada <ada@anthropic.com.example.org>",
        "Ada <ada+gemini-code-assist[bot]@example.com>",
        "Ada Lovelace (aider fan) <ada@example.com>",
        # People who work at an AI vendor whose tools have their own addresses
        "Jane Doe <jane@ampcode.com>",
        "Bob <bob@aider.chat>",
        # Bots that aren't AI tools
        "dependabot[bot] <49699333+dependabot[bot]@users.noreply.github.com>",
    ],
)
def test_ai_tool_ignores_people_and_other_bots(identity):
    assert check.ai_tool(identity) is None


def test_known_ai_tools_are_lowercase():
    for tool, entries in check.KNOWN_AI_TOOLS.items():
        assert entries, tool
        for entry in entries:
            assert entry == entry.strip().lower(), f"{tool}: {entry!r}"
            assert entry.count("@") <= 1, f"{tool}: {entry!r}"
            assert not entry.endswith("[bot]") or "@" not in entry, f"{tool}: {entry!r}"


# Commits


def test_ai_credits_finds_trailers_and_authors():
    commits = [
        commit(sha="aaaaaaa111"),
        ai_commit() | {"sha": "bbbbbbb222"},
        commit(author="Cursor Agent <cursoragent@cursor.com>", sha="ccccccc333"),
    ]
    credits = check.ai_credits(commits)
    assert len(credits) == 2
    assert "bbbbbbb" in credits[0] and "Claude" in credits[0] and CLAUDE in credits[0]
    assert "ccccccc" in credits[1] and "Cursor" in credits[1]


def test_ai_credits_ignores_human_coauthors():
    assert check.ai_credits([commit(f"Pair on it\n\nCo-authored-by: {HUMAN}")]) == []


def test_vendor_domains_match_coauthors_but_not_authors():
    # Someone who works at an AI vendor commits their own work from its domain
    staff = "Ann <ann@anthropic.com>"
    assert check.ai_credits([commit(author=staff)]) == []
    assert check.ai_tool(staff, author=True) is None
    assert len(check.ai_credits([commit(f"Pair on it\n\nCo-authored-by: {staff}")])) == 1
    # A tool's own address still matches its commits
    assert len(check.ai_credits([commit(author=CLAUDE)])) == 1
    assert check.ai_tool(CLAUDE, author=True) == "Claude"


def test_ai_credits_tolerates_a_missing_author():
    bare = {"sha": "abc", "commit": {"message": "Subject", "author": None}}
    assert check.ai_credits([bare]) == []


# Checkboxes


@pytest.mark.parametrize(("mark", "ticked"), [(" ", False), ("x", True), ("X", True)])
def test_checkbox_reads_the_tick(mark, ticked):
    body = pr_body(ai_used=mark)
    assert check.checkbox(body, check.PR_AI_BOX) is ticked
    assert check.checkbox(body, check.PR_NO_AI_BOX) is False


def test_checkbox_handles_other_list_markers_and_line_endings():
    body = "* [x] No AI tools wrote this.\r\n1. [ ] AI tools were used.\r\n"
    assert check.checkbox(body, check.PR_NO_AI_BOX) is True
    assert check.checkbox(body, check.PR_AI_BOX) is False


@pytest.mark.parametrize("body", [None, "", "Bumps foo from 1.0 to 2.0.", "- [x] Something else"])
def test_checkbox_is_none_when_missing(body):
    assert check.checkbox(body, check.PR_AI_BOX) is None


@pytest.mark.parametrize(
    "hidden",
    [
        "<!--\n- [x] AI tools were used\n-->",
        "<!-- - [x] AI tools were used -->",
        "  <!-- Notes\n- [x] AI tools were used\nend --> - [x] AI tools were used",
        "```markdown\n- [x] AI tools were used\n```",
        "~~~\n- [x] AI tools were used\n~~~",
        "```\n- [x] AI tools were used\n  ```  ",
        # A closing fence can be longer, but not shorter, than the opening one
        "````\n- [x] AI tools were used\n`````",
        "````\n```\n- [x] AI tools were used\n````",
        # and must use the same character
        "~~~\n```\n- [x] AI tools were used\n~~~",
        "```\n~~~\n- [x] AI tools were used\n```",
        # A backtick in a tilde fence's info string is fine
        "~~~ `odd` info\n- [x] AI tools were used\n~~~",
        # Indented by 4 spaces or a tab, a list item is code
        "Text.\n\n    - [x] AI tools were used",
        "\t- [x] AI tools were used",
        # An HTML comment hides everything up to "-->", even past the end of a list item
        "- Notes\n  <!-- unclosed\n- [x] AI tools were used\n<!-- -->",
    ],
)
def test_checkbox_ignores_comments_and_code(hidden):
    body = f"{hidden}\n\n- [ ] AI tools were used: for real\n"
    assert check.checkbox(body, check.PR_AI_BOX) is False


@pytest.mark.parametrize(
    "text",
    [
        # Inline code isn't a fence, even at the start of a line
        "```uv run pytest``` passes.",
        "``` `code` ```",
        # An inline comment that isn't closed is text
        "Escape a literal `<!--` in templates.",
        "Some <!-- text",
        # Stray openers that are never closed hide nothing here
        "```",
        "~~~~",
        "<!-- Unclosed",
        # A fence's opener can't be indented by 4 spaces
        "    ```",
    ],
)
def test_checkbox_reads_boxes_after_markdown_that_hides_nothing(text):
    body = f"## Testing\n\n{text}\n\n" + pr_body(ai_used="x")
    assert check.checkbox(body, check.PR_AI_BOX) is True
    assert check.checkbox(body, check.PR_NO_AI_BOX) is False


def test_checkbox_reads_boxes_after_a_closed_block_inside_an_unclosed_one():
    body = "```\n<!--\n- [x] AI tools were used\n-->\n- [ ] AI tools were used: for real\n"
    assert check.checkbox(body, check.PR_AI_BOX) is False


# GitHub's Markdown API renders each of these with the box shown or not, as listed
@pytest.mark.parametrize(
    ("markdown", "shown"),
    [
        # The end of a list item ends the code block in it, so a later fence can't
        ("- Notes\n  ```\n  unclosed\n- [x] AI tools were used\n\n```\nlater\n```", True),
        ("- a\n  - b\n    ```\n    code\n  - [x] AI tools were used\n\n```\nlater\n```", True),
        # including after a line that lazily continues the list item's paragraph
        ("- item\nlazy\n  ```\n  code\n- [x] AI tools were used\n\n```\nlater\n```", True),
        # In a list item, a closing fence can be indented by up to 3 more spaces
        ("- Notes\n  ```\n  code\n     ```\n  - [x] AI tools were used\n\n```\nlater\n```", True),
        # Task list items can be nested
        ("- a\n  - b\n    - [x] AI tools were used", True),
        ("- a\n\n  - [x] AI tools were used", True),
        # Outside a list, only a closing fence ends a code block, whatever the indentation
        ("  ```\n- [x] AI tools were used\n  ```", False),
        # "2." starts a new list, which a less indented fence ends
        ("- item\n2. lazy\n  ```\n  code\n- [x] AI tools were used\n\n```", False),
        # Code in a list item
        ("- a\n\n      - [x] AI tools were used", False),
        ("- ```\n  - [x] AI tools were used\n  ```", False),
        ("-      - [x] AI tools were used", False),
        # "- - -" is a thematic break, not a list item
        ("- - -\n  ```\n- [x] AI tools were used\n\n```", False),
        # Only "1." can start an ordered list in the middle of a paragraph
        ("Text.\n2. [x] AI tools were used", False),
        # but any list item can follow a block quote
        ("> quote\n2. [x] AI tools were used", True),
        ("> quote\nlazy\n2. [x] AI tools were used", True),
        ("- > quote\n  2. [x] AI tools were used", True),
        ("> quote\n-\n    ```\n  - [x] AI tools were used\n\n```", False),
        # 4 spaces continue a paragraph rather than start code or a list item
        ("Text.\n    - [x] AI tools were used", False),
    ],
)
def test_task_items_follow_commonmark(markdown, shown):
    assert ((True, "AI tools were used") in check.task_items(markdown)) is shown


@pytest.mark.parametrize(
    "markdown",
    [
        "```\n" + PR_TEMPLATE_SECTION.format(no_ai=" ", ai_used="x") + "```",
        "<!--\n- [ ] No AI tools\n- [x] AI tools were used\n-->",
        "> - [ ] No AI tools\n> - [x] AI tools were used",
        # GitHub shows this box, since the first fence is part of the <div> HTML block,
        # which this script doesn't follow: it reads the fences as a code block
        "<div>\n```\n\n- [x] AI tools were used\n\n```",
    ],
)
def test_boxes_that_github_may_hide_are_read_rather_than_skipped(markdown):
    assert check.checkbox(markdown, check.PR_AI_BOX) is True
    errors, warnings = check.check_pull_request([], markdown, [commit()])
    assert len(errors) == 1 and "AI tools were used" in errors[0]
    assert any("code block, comment or block quote" in warning for warning in warnings)


def test_the_hidden_boxes_warning_does_not_claim_github_hides_quoted_boxes():
    # GitHub shows task list items in a block quote, which this script reads as text
    markdown = "> - [ ] No AI tools\n> - [x] AI tools were used"
    _, warnings = check.check_pull_request(["ai-generated"], markdown, [commit()])
    assert len(warnings) == 1
    assert "GitHub doesn't show" not in warnings[0]
    assert "only found in" in warnings[0]


# Pull requests


def assert_passes(labels, body, commits):
    errors, _ = check.check_pull_request(labels, body, commits)
    assert errors == []


def assert_fails(labels, body, commits, *phrases):
    errors, _ = check.check_pull_request(labels, body, commits)
    assert len(errors) == 1
    for phrase in phrases:
        assert phrase in errors[0]


def test_ai_commits_need_the_label():
    assert_fails([], pr_body(), [commit(), ai_commit()], "ai-generated", "Claude", CLAUDE)


def test_ai_commits_with_the_label_pass():
    assert_passes(["ai-generated"], pr_body(ai_used="x"), [commit(), ai_commit()])


def test_the_label_is_matched_ignoring_case():
    assert_passes(["AI-Generated"], pr_body(ai_used="x"), [ai_commit()])


@pytest.mark.parametrize(
    ("labels", "body"),
    [([], pr_body(no_ai="x")), (["ai-generated"], pr_body(ai_used="x"))],
)
def test_ticking_the_right_box_neither_fails_nor_warns(labels, body):
    assert check.check_pull_request(labels, body, [commit()]) == ([], [])


def test_human_pull_requests_pass():
    assert_passes(["enhancement"], pr_body(no_ai="x"), [commit()])


def test_ticking_ai_used_needs_the_label():
    assert_fails([], pr_body(ai_used="x"), [commit()], "AI tools were used", "ai-generated")


def test_ticking_no_ai_contradicts_the_label():
    assert_fails(
        ["ai-generated"], pr_body(no_ai="x"), [commit()], "No AI tools", "remove the label"
    )


def test_ticking_both_boxes_fails():
    assert_fails(["ai-generated"], pr_body(no_ai="x", ai_used="x"), [commit()], "both")


def test_ai_commits_contradict_ticking_no_ai():
    # Report both fixes at once rather than one after the other
    errors, _ = check.check_pull_request([], pr_body(no_ai="x"), [ai_commit()])
    assert len(errors) == 2
    assert "Claude" in errors[0]
    assert "No AI tools" in errors[1] and "AI tools were used" in errors[1]


def test_ai_commits_with_the_label_and_no_ai_ticked_fail_once():
    errors, _ = check.check_pull_request(["ai-generated"], pr_body(no_ai="x"), [ai_commit()])
    assert len(errors) == 1
    assert "No AI tools" in errors[0]
    assert "remove the label" not in errors[0]


def test_label_without_ai_commits_is_fine():
    # An AI tool may have written only the description.
    assert_passes(["ai-generated"], pr_body(ai_used="x"), [commit()])


@pytest.mark.parametrize("body", [None, "", "Bumps foo from 1.0 to 2.0."])
def test_descriptions_without_the_boxes_only_warn(body):
    errors, warnings = check.check_pull_request(["dependencies"], body, [commit()])
    assert errors == []
    assert len(warnings) == 1
    assert "no AI assistance boxes" in warnings[0]


def test_descriptions_without_the_boxes_are_still_checked_against_the_commits():
    assert_fails([], "Bumps foo from 1.0 to 2.0.", [ai_commit()], "ai-generated")


def test_unticked_boxes_only_warn():
    errors, warnings = check.check_pull_request([], pr_body(), [commit()])
    assert errors == []
    assert len(warnings) == 1
    assert "Tick one" in warnings[0]


def test_all_problems_are_reported_together():
    errors, _ = check.check_pull_request(
        [], pr_body(no_ai="x", ai_used="x"), [ai_commit(), ai_commit()]
    )
    assert len(errors) == 2


@pytest.mark.parametrize(
    "testing",
    [
        "```uv run pytest``` passes.",
        "Escape a literal `<!--` in templates.",
        "````\nuv run pytest\n`````",
    ],
)
def test_markdown_in_the_description_cannot_hide_a_ticked_box(testing):
    body = f"## Testing\n\n{testing}\n\n" + PR_TEMPLATE_SECTION.format(no_ai=" ", ai_used="x")
    assert_fails([], body, [commit()], "AI tools were used", "ai-generated")


def test_ai_commits_by_tool_name_need_the_label():
    trailer = "Co-authored-by: GitHub Copilot <copilot@github.com>"
    assert_fails([], pr_body(), [ai_commit(trailer)], "GitHub Copilot", "ai-generated")


# Issues


ISSUE_BODY = """\
### What problem would this solve?

Something.

### AI assistance

- [{mark}] An AI tool wrote or substantially shaped this issue. I've ended it with a \
"Generated with <tool>" line.
"""


@pytest.mark.parametrize(("mark", "ticked"), [(" ", False), ("X", True), ("x", True)])
def test_issue_ticks_ai(mark, ticked):
    assert check.issue_ticks_ai(ISSUE_BODY.format(mark=mark)) is ticked


@pytest.mark.parametrize("body", [None, "", "A blank issue."])
def test_issue_without_the_form_does_not_tick_ai(body):
    assert check.issue_ticks_ai(body) is False


# The templates must keep the boxes this script looks for


def test_pull_request_template_has_both_boxes():
    template = (GITHUB_DIR / "pull_request_template.md").read_text()
    assert check.checkbox(template, check.PR_NO_AI_BOX) is False
    assert check.checkbox(template, check.PR_AI_BOX) is False


def test_issue_forms_have_the_ai_box():
    forms = [
        path for path in (GITHUB_DIR / "ISSUE_TEMPLATE").glob("*.yml") if path.stem != "config"
    ]
    assert forms
    for form in forms:
        assert f"- label: {check.ISSUE_AI_BOX}" in form.read_text(), form.name


# Command line


def write_json(path, data):
    path.write_text(json.dumps(data))
    return str(path)


def comparison(commits, total=None, page_size=None):
    """GET /repos/{owner}/{repo}/compare/{basehead} JSON, as pages if `page_size` is set."""
    total = len(commits) if total is None else total
    if page_size is None:
        return {"status": "ahead", "total_commits": total, "commits": commits}
    return [
        {"status": "ahead", "total_commits": total, "commits": commits[start : start + page_size]}
        for start in range(0, len(commits), page_size)
    ]


def run_pr(tmp_path, labels, body, commits, page_size=None, total=None):
    pull = {"number": 7, "body": body, "labels": [{"name": name} for name in labels]}
    pull_path = write_json(tmp_path / "pull.json", pull)
    commits_path = write_json(tmp_path / "commits.json", comparison(commits, total, page_size))
    return check.main(["pr", pull_path, commits_path])


def test_read_commits_joins_the_pages():
    commits = [commit(sha=f"{index:07d}") for index in range(5)]
    assert check.read_commits(comparison(commits, page_size=2)) == (commits, 5)
    assert check.read_commits(comparison(commits)) == (commits, 5)
    assert check.read_commits(comparison([])) == ([], 0)


def test_main_passes_a_well_labelled_pull_request(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert run_pr(tmp_path, ["ai-generated"], pr_body(ai_used="x"), [ai_commit()]) == 0
    assert "1 commit" in capsys.readouterr().out


def test_main_fails_with_annotations_in_github_actions(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    commits = [commit(), commit(), ai_commit()]
    assert run_pr(tmp_path, [], pr_body(), commits, page_size=2) == 1
    out = capsys.readouterr().out
    assert out.startswith("::error title=AI attribution::")
    assert "%0A" in out  # multi-line messages are escaped onto one line


def test_main_fails_when_commits_are_missing(tmp_path, capsys, monkeypatch):
    # Commits that weren't read could credit an AI tool
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert run_pr(tmp_path, [], None, [commit()], total=300) == 1
    assert "Only 1 of the 300 commits" in capsys.readouterr().out


@pytest.mark.parametrize(("mark", "output"), [("X", "true"), (" ", "false")])
def test_main_issue_prints_whether_ai_is_ticked(tmp_path, capsys, mark, output):
    event = {"issue": {"number": 3, "body": ISSUE_BODY.format(mark=mark)}}
    assert check.main(["issue", write_json(tmp_path / "event.json", event)]) == 0
    assert capsys.readouterr().out == f"{output}\n"
