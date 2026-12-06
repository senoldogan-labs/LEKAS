"""Size and style limits that ruff cannot express (AGENTS.md rules R4 and R6).

- every Python file in src/, scripts/ and tests/, and every Swift file in apple/: at most 400 lines
- every function: at most 60 lines
- functions in lekas.core: no default parameter values (callers pass every argument)

Usage: uv run python scripts/limits.py
"""

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKED = ("src", "scripts", "tests")
CORE = ROOT / "src" / "lekas" / "core"
MAX_FILE_LINES = 400
MAX_FUNCTION_LINES = 60


@dataclass(frozen=True)
class Breach:
    """One broken limit, with where it is."""

    path: Path
    line: int
    message: str


def length_breaches(path: Path, source: str) -> list[Breach]:
    """The file-length limit, for any source file."""
    line_count = source.count("\n")
    if line_count > MAX_FILE_LINES:
        return [Breach(path, 1, f"file has {line_count} lines (max {MAX_FILE_LINES}); split it")]
    return []


def file_breaches(path: Path, source: str) -> list[Breach]:
    """Every limit that one Python file breaks."""
    found = length_breaches(path, source)
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        length = (node.end_lineno or node.lineno) - node.lineno + 1
        if length > MAX_FUNCTION_LINES:
            found.append(Breach(path, node.lineno, f"{node.name} has {length} lines (max {MAX_FUNCTION_LINES})"))
        has_defaults = bool(node.args.defaults) or any(d is not None for d in node.args.kw_defaults)
        if path.is_relative_to(CORE) and has_defaults:
            found.append(Breach(path, node.lineno, f"{node.name} has default parameter values (core forbids them)"))
    return found


def all_breaches(root: Path) -> list[Breach]:
    """Every limit broken under the checked folders of the repo."""
    python = sorted(p for folder in CHECKED for p in (root / folder).rglob("*.py"))
    swift = sorted(p for p in (root / "apple").rglob("*.swift") if ".build" not in p.parts)
    return [b for path in python for b in file_breaches(path, path.read_text())] + [
        b for path in swift for b in length_breaches(path, path.read_text())
    ]


def main() -> int:
    """Print every breach and return a failing exit code when there is one."""
    breaches = all_breaches(ROOT)
    for breach in breaches:
        sys.stdout.write(f"{breach.path.relative_to(ROOT)}:{breach.line}: {breach.message}\n")
    return 1 if breaches else 0


if __name__ == "__main__":
    sys.exit(main())
