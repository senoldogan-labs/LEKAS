"""The seed scenarios in evals/ load, are tagged, and point at fixtures that exist."""

from pathlib import Path

from lekas.core.evals import ToolCalled
from lekas.evals.command import fixtures_url, load_scenarios

REPO = Path(__file__).parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "browser"


def test_the_seed_scenarios_load_and_every_page_they_open_exists() -> None:
    scenarios = load_scenarios(REPO / "evals", None)
    assert len(scenarios) == 8
    assert fixtures_url(REPO / "evals") == FIXTURES.as_uri()
    for scenario in scenarios:
        pages = {word.removeprefix("{fixtures}/") for word in scenario.prompt.split() if word.startswith("{fixtures}/")}
        assert all((FIXTURES / page).is_file() for page in pages), scenario.name


def test_tags_pick_subsets_and_tool_checks_name_real_tools() -> None:
    assert [s.name for s in load_scenarios(REPO / "evals", "macos")] == ["desktop-calculator"]
    assert [s.name for s in load_scenarios(REPO / "evals", "memory")] == ["memory-remember", "memory-recall"]
    assert len(load_scenarios(REPO / "evals", "browser")) == 4
    prefixes = {c.prefix for s in load_scenarios(REPO / "evals", None) for c in s.checks if isinstance(c, ToolCalled)}
    assert prefixes <= {
        "mcp__lekas__browser_",
        "mcp__lekas__browser_act",
        "mcp__lekas__memory_save",
        "mcp__lekas__memory_search",
        "mcp__lekas__desktop_",
    }
