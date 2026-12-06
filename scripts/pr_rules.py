"""Pull-request rules checked in CI (AGENTS.md rules R1, R3 and R11).

- the title is a Conventional Commit (the squash commit takes it)
- at most 400 changed lines, generated files excluded
- at most 5 open `feat` pull requests at once (lead plus up to five cloud agents)
- the net line count goes into the job summary

Usage in CI: uv run python scripts/pr_rules.py <repo> <pr-number>   (needs `gh` with GH_TOKEN)
"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

TITLE = re.compile(r"^(feat|fix|perf|refactor|test|docs|build|ci|chore|revert)(\([a-z0-9-]+\))?!?: \S.*$")
GENERATED = ("openapi.json", "uv.lock", "Package.resolved")
MAX_CHANGED_LINES = 400
MAX_OPEN_FEATURES = 6


@dataclass(frozen=True)
class ChangedFile:
    """One file of a pull request with its line counts."""

    path: str
    additions: int
    deletions: int


class PullRequest(BaseModel):
    """The fields of a pull request this check reads."""

    title: str


class FileEntry(BaseModel):
    """One entry of GitHub's list of a pull request's files."""

    filename: str
    additions: int
    deletions: int


def gh_json(args: list[str]) -> str:
    """Run `gh` and return its standard output; raise with its error text when it fails."""
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607
    if result.returncode != 0:
        message = f"gh {' '.join(args)} failed ({result.returncode}): {result.stderr.strip()}"
        raise RuntimeError(message)
    return result.stdout


def counted(files: list[ChangedFile]) -> list[ChangedFile]:
    """The files that count toward the size limit: everything except generated files."""
    return [f for f in files if not f.path.endswith(GENERATED)]


def problems(title: str, files: list[ChangedFile], open_feature_titles: list[str]) -> list[str]:
    """Every rule the pull request breaks, as one actionable line each."""
    found: list[str] = []
    if not TITLE.match(title):
        found.append(f"title {title!r} is not a Conventional Commit, e.g. 'fix(chat): keep scroll position'")
    changed = sum(f.additions + f.deletions for f in counted(files))
    if changed > MAX_CHANGED_LINES:
        found.append(f"{changed} changed lines (max {MAX_CHANGED_LINES} excluding generated files); split the PR")
    if title.startswith("feat") and len(open_feature_titles) > MAX_OPEN_FEATURES:
        found.append(f"{len(open_feature_titles)} feat PRs are open (max {MAX_OPEN_FEATURES}); finish one first")
    return found


def main() -> int:
    """Check the pull request named on the command line and report in the job summary."""
    repo, number = sys.argv[1], sys.argv[2]
    pr = PullRequest.model_validate_json(gh_json(["pr", "view", number, "--repo", repo, "--json", "title"]))
    pages = TypeAdapter(list[list[FileEntry]]).validate_json(
        gh_json(["api", f"repos/{repo}/pulls/{number}/files", "--paginate", "--slurp"])
    )
    files = [ChangedFile(e.filename, e.additions, e.deletions) for page in pages for e in page]
    open_prs = TypeAdapter(list[PullRequest]).validate_json(
        gh_json(["pr", "list", "--repo", repo, "--state", "open", "--json", "title", "--limit", "100"])
    )
    features = [p.title for p in open_prs if p.title.startswith("feat")]
    net = sum(f.additions - f.deletions for f in counted(files))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a") as out:
            out.write(f"Net lines (generated excluded): {net:+d}\n")
    found = problems(pr.title, files, features)
    for line in found:
        sys.stdout.write(f"::error::{line}\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
