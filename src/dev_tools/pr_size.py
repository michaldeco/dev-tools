"""Changed code lines on a branch: the PR size that counts.

    pr-size [--base main] [--limit 200]

Counts lines added and removed in .py files against the point where the
branch left the base branch, uncommitted changes and new files included.
Blank lines, comments and docstrings don't count, nor do docs or config:
explanation shouldn't make a PR "too big". Python's own tokenizer decides
what a comment or docstring is.

Moved here from the scripts/code_lines.py copies in gang-run and
slack-order-bot (2026-12-09), so all repositories count the same way.
"""

import io
import subprocess
import tokenize
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

import typer

DEFAULT_BASE = "main"
"""The branch PRs are compared with."""

DEFAULT_LIMIT = 200
"""Changed code lines per PR, by agreement; only shown, never enforced."""

# Tokens that are never code: comments and line ends inside brackets.
NOT_CODE = (tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER)
# Tokens that end or start a statement; a string right after one is a docstring.
STATEMENT_BOUNDARY = (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)


def code_line_numbers(source: str) -> set[int]:
    r"""Line numbers (from 1) that hold code, not blanks, comments or docstrings.

    Parameters
    ----------
    source
        A whole Python file.

    Returns
    -------
    set of int
        The numbers of its code lines; a statement over several lines
        counts every line.

    Examples
    --------
    >>> sorted(code_line_numbers("'A docstring.'\n\n# a comment\nx = 1  # one\n"))
    [4]
    """
    lines: set[int] = set()
    previous: tokenize.TokenInfo | None = None
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in NOT_CODE:
            continue
        is_docstring = token.type == tokenize.STRING and (
            previous is None or previous.type in STATEMENT_BOUNDARY
        )
        if token.type not in STATEMENT_BOUNDARY and not is_docstring:
            lines.update(range(token.start[0], token.end[0] + 1))
        previous = token
    return lines


def git(*args: str) -> str:
    """Output of a git command.

    Parameters
    ----------
    *args
        The git arguments, e.g. "diff", "--name-only", base.

    Returns
    -------
    str
        What git printed.

    Raises
    ------
    subprocess.CalledProcessError
        If git fails (e.g. not a git repository, unknown branch).
    """
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def old_source(base: str, path: str) -> str:
    """The file as it was at base.

    Parameters
    ----------
    base
        The commit to compare with (where the branch left main).
    path
        The file, relative to the repository root.

    Returns
    -------
    str
        Its text at base; empty if it didn't exist there (added on the branch).
    """
    shown = subprocess.run(["git", "show", f"{base}:{path}"], capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else ""


def changed_line_numbers(base: str, path: str) -> tuple[set[int], set[int]]:
    """Lines removed and added in one file since base.

    Parameters
    ----------
    base
        The commit to compare with.
    path
        The file, relative to the repository root.

    Returns
    -------
    tuple of (set of int, set of int)
        Removed lines (numbered as in base) and added lines (numbered as
        on disk now).
    """
    removed: set[int] = set()
    added: set[int] = set()
    for line in git("diff", "-U0", base, "--", path).splitlines():
        if line.startswith("@@"):  # @@ -start,count +start,count @@
            old, new = line.split()[1:3]
            removed |= hunk_lines(old)
            added |= hunk_lines(new)
    return removed, added


def hunk_lines(span: str) -> set[int]:
    """The line numbers of a hunk header part such as "-12,3" or "+7".

    Parameters
    ----------
    span
        One side of a git diff hunk header: sign, first line, and an
        optional count (missing means 1).

    Returns
    -------
    set of int
        The lines it covers; empty for a count of 0 (nothing on that side).

    Examples
    --------
    >>> hunk_lines("+7,3") == {7, 8, 9}
    True
    >>> hunk_lines("-4,0"), hunk_lines("+5")
    (set(), {5})
    """
    start, _, count = span[1:].partition(",")
    first, n = int(start), int(count) if count else 1
    return set(range(first, first + n))


@dataclass
class Report:
    """What changed on a branch, in code lines.

    Attributes
    ----------
    files
        Changed code lines per .py file (only files with any).
    all_lines
        Every changed line in the whole diff, any file, for comparison.
    """

    files: dict[str, int] = field(default_factory=dict)
    all_lines: int = 0

    @property
    def total(self) -> int:
        """Changed code lines in all files.

        Returns
        -------
        int
            The sum over `files`.
        """
        return sum(self.files.values())


def measure(base_branch: str) -> Report:
    """Count the changed code lines in the current repository.

    Parameters
    ----------
    base_branch
        The branch to compare with; the comparison starts where the
        current branch left it (their merge base).

    Returns
    -------
    Report
        Changed code lines per file, and all changed lines.
    """
    base = git("merge-base", base_branch, "HEAD").strip()
    tracked = git("diff", "--name-only", base).split()
    untracked = git("ls-files", "--others", "--exclude-standard").split()
    report = Report()
    for path in sorted({p for p in tracked + untracked if p.endswith(".py")}):
        new = Path(path).read_text() if Path(path).exists() else ""
        if path in untracked:
            count = len(code_line_numbers(new))
        else:
            removed, added = changed_line_numbers(base, path)
            old = old_source(base, path)
            count = len(removed & code_line_numbers(old)) + len(added & code_line_numbers(new))
        if count:
            report.files[path] = count
    # The whole diff, for reference: tracked changes plus new files' lines.
    report.all_lines = sum(
        int(n)
        for line in git("diff", "--numstat", base).splitlines()
        for n in line.split()[:2]
        if n.isdigit()
    ) + sum(len(Path(p).read_text().splitlines()) for p in untracked if Path(p).is_file())
    return report


app = typer.Typer(add_completion=False)
"""The `pr-size` command (one command, so no subcommand name to type)."""


# --help shows the docstring only up to the form feed (\f), Click's marker
# for "the rest is for code readers"; the options have their own help texts.
@app.command()
def main(
    base: Annotated[str, typer.Option(help="The branch to compare with.")] = DEFAULT_BASE,
    limit: Annotated[int, typer.Option(min=1, help="The agreed maximum PR size.")] = DEFAULT_LIMIT,
) -> None:
    """Changed code lines on this branch: the PR size that counts.

    Lines added and removed in .py files since the branch left the base
    branch, uncommitted changes and new files included. Blank lines,
    comments and docstrings don't count.
    \f

    Parameters
    ----------
    base
        The branch to compare with.
    limit
        The agreed PR size, shown next to the total.
    """  # noqa: D301 (the \f above is meant: see the comment on @app.command)
    report = measure(base)
    for path, count in report.files.items():
        print(f"{count:5d}  {path}")
    print(
        f"{report.total:5d}  code lines changed (limit ~{limit});"
        f" {report.all_lines} lines in the whole diff"
    )
