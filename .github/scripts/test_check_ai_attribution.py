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
    """A commit as GET /repos/{owner}/{repo}/pulls/{number}/commits returns it."""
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
        (CLAUDE, "Claude"),
        ("Claude <NoReply@Anthropic.com>", "Claude"),
        ("claude[bot] <209825114+claude[bot]@users.noreply.github.com>", "Claude"),
        ("Copilot <175728472+Copilot@users.noreply.github.com>", "GitHub Copilot"),
        (
            "copilot-swe-agent[bot] <198982749+Copilot@users.noreply.github.com>",
            "GitHub Copilot",
        ),
        ("Cursor <cursoragent@cursor.com>", "Cursor"),
        ("aider (gpt-4o) <noreply@aider.chat>", "Aider"),
        ("aider (ollama_chat/qwen3-coder:30b) <aider@aider.chat>", "Aider"),
        ("Ada Lovelace (aider) <ada@example.com>", "Aider"),
        (
            "devin-ai-integration[bot] <158243242+devin-ai-integration[bot]@users.noreply.github.com>",
            "Devin",
        ),
        ("openhands <openhands@all-hands.dev>", "OpenHands"),
        ("Amp <amp@ampcode.com>", "Amp"),
        ("Warp <agent@warp.dev>", "Warp"),
    ],
)
def test_ai_tool_recognises_known_tools(identity, tool):
    assert check.ai_tool(identity) == tool


@pytest.mark.parametrize(
    "identity",
    [
        HUMAN,
        "Claude Monet <claude@example.com>",
        "Copilot Fan <12345+copilotfan@users.noreply.github.com>",
        "dependabot[bot] <49699333+dependabot[bot]@users.noreply.github.com>",
    ],
)
def test_ai_tool_ignores_people_and_other_bots(identity):
    assert check.ai_tool(identity) is None


def test_known_ai_identities_are_lowercase_and_specific():
    for pattern in check.KNOWN_AI_IDENTITIES:
        assert pattern == pattern.lower()
        assert len(pattern) >= 6, f"{pattern!r} is too short to identify a tool reliably"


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


def test_checkbox_ignores_comments_and_code_blocks():
    body = (
        "<!--\n- [x] AI tools were used\n-->\n"
        "```markdown\n- [x] AI tools were used\n```\n"
        "~~~\n- [x] AI tools were used\n~~~\n"
        "- [ ] AI tools were used: for real\n"
    )
    assert check.checkbox(body, check.PR_AI_BOX) is False


def test_checkbox_counts_text_inside_an_unclosed_code_block_as_code():
    assert check.checkbox("```\n- [x] AI tools were used\n", check.PR_AI_BOX) is None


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
def test_descriptions_without_the_template_are_not_checked(body):
    errors, warnings = check.check_pull_request(["dependencies"], body, [commit()])
    assert errors == []
    assert warnings == []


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


def run_pr(tmp_path, labels, body, commits, pages=False, total=None):
    pull = {
        "number": 7,
        "body": body,
        "labels": [{"name": name} for name in labels],
        "commits": len(commits) if total is None else total,
    }
    pull_path = write_json(tmp_path / "pull.json", pull)
    commits_path = write_json(tmp_path / "commits.json", [commits] if pages else commits)
    return check.main(["pr", pull_path, commits_path])


def test_main_passes_a_well_labelled_pull_request(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert run_pr(tmp_path, ["ai-generated"], pr_body(ai_used="x"), [ai_commit()]) == 0
    assert "1 commit" in capsys.readouterr().out


def test_main_fails_with_annotations_in_github_actions(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert run_pr(tmp_path, [], pr_body(), [ai_commit()], pages=True) == 1
    out = capsys.readouterr().out
    assert out.startswith("::error title=AI attribution::")
    assert "%0A" in out  # multi-line messages are escaped onto one line


def test_main_warns_when_github_truncates_the_commit_list(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert run_pr(tmp_path, [], None, [commit()], total=300) == 0
    assert "first 1 of 300" in capsys.readouterr().out


@pytest.mark.parametrize(("mark", "output"), [("X", "true"), (" ", "false")])
def test_main_issue_prints_whether_ai_is_ticked(tmp_path, capsys, mark, output):
    event = {"issue": {"number": 3, "body": ISSUE_BODY.format(mark=mark)}}
    assert check.main(["issue", write_json(tmp_path / "event.json", event)]) == 0
    assert capsys.readouterr().out == f"{output}\n"
