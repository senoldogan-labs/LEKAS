"""The pull-request rules are a pure function of the title, the files and the open feature PRs."""

from pr_rules import ChangedFile, problems


def test_a_small_conventional_pr_passes() -> None:
    files = [ChangedFile("src/lekas/core/models.py", 30, 5), ChangedFile("uv.lock", 900, 900)]
    assert problems("fix(chat): keep scroll position", files, []) == []


def test_a_big_pr_with_a_free_title_breaks_two_rules() -> None:
    found = problems("Update stuff", [ChangedFile("src/lekas/a.py", 300, 200)], [])
    assert len(found) == 2


def test_a_seventh_open_feature_is_refused() -> None:
    titles = [f"feat: {n}" for n in range(7)]
    found = problems("feat: 6", [ChangedFile("a.py", 1, 0)], titles)
    assert found == ["7 feat PRs are open (max 6); finish one first"]
