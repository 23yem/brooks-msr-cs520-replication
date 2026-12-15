from rq3.stages.s4_agent import attribute


def test_trailer_identifies_claude():
    a = attribute("alice", "feature/x", None,
                  ["Add login\n\nCo-Authored-By: Claude <noreply@anthropic.com>"])
    assert a.agent == "claude"
    assert "trailer:claude" in a.sources


def test_bot_login_and_branch_agree():
    assert attribute("copilot-swe-agent[bot]", "copilot/fix-123").agent == "copilot"


def test_conflicting_sources_are_flagged():
    assert attribute("alice", "codex/feat", "Generated with [Claude Code]").agent == "conflict"


def test_no_evidence_is_unknown():
    assert attribute("alice", "main", "Implements the spec.", ["wip"]).agent == "unknown"


def test_human_named_claude_in_branch_middle_is_not_matched():
    # Only a `claude/` prefix counts; "fix-claude-docs" is a human branch name.
    assert attribute("alice", "fix-claude-docs").agent == "unknown"
