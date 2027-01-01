"""Changed code lines on a branch: the PR size that counts.

    pr-size [--base main] [--limit 100]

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
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

import typer

DEFAULT_BASE = "main"
"""The branch PRs are compared with."""

DEFAULT_LIMIT = 100
"""Changed code lines per PR, by agreement; only shown, never enforced.
(200 until 2026-12-15, 150 until 2026-12-17.)"""

# Tokens that are never code: comments, line ends inside brackets, the end.
NOT_CODE = (tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER)
# Tokens that end or start a statement.
STATEMENT_BOUNDARY = (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)

DIFF_FLAGS = ("--no-color", "--no-ext-diff", "-M")
"""Pinned for every diff: the user's git config (color.ui=always, an external
diff tool) must not change the output parsed here; -M detects renames."""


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

    Raises
    ------
    tokenize.TokenError
        If the source can't be tokenized (an unclosed bracket or string).
    SyntaxError
        If its indentation is inconsistent.

    Examples
    --------
    >>> sorted(code_line_numbers("'A docstring.'\n\n# a comment\nx = 1  # one\n"))
    [4]
    """
    tokens = [
        token
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type not in NOT_CODE
    ]
    lines: set[int] = set()
    for statement in _statements(tokens):
        if _is_docstring(statement):
            continue
        for token in statement:
            if token.type not in STATEMENT_BOUNDARY:
                lines.update(range(token.start[0], token.end[0] + 1))
    return lines


def _statements(
    tokens: list[tokenize.TokenInfo],
) -> Iterator[list[tokenize.TokenInfo]]:
    """The tokens grouped into statements.

    A NEWLINE token ends a statement (NL, a line end inside brackets, has
    already been filtered out, so a statement over several lines stays
    one statement).

    Parameters
    ----------
    tokens
        A file's tokens without comments and line ends inside brackets
        (NOT_CODE).

    Yields
    ------
    list of tokenize.TokenInfo
        One statement's tokens, its closing NEWLINE included; INDENT and
        DEDENT tokens go with the statement that follows them. Tokens
        after the last NEWLINE (DEDENTs at the end of the file) come as a
        last, shorter group.
    """
    # Collect tokens into a list; after a NEWLINE token,
    # yield the list and start a new one.
    statement: list[tokenize.TokenInfo] = []
    for token in tokens:
        statement.append(token)
        if token.type == tokenize.NEWLINE:
            yield statement
            statement = []

    # At the end, yield what is left (if anything).
    if statement:
        yield statement


def _is_docstring(statement: list[tokenize.TokenInfo]) -> bool:
    '''Whether a statement is nothing but a string, like a docstring.

    "Nothing but strings" includes implicit concatenation ("a" "b"). A
    string that starts a longer statement, such as """SELECT ...""".format(x),
    makes the statement code.

    Parameters
    ----------
    statement
        One statement's tokens, as from `_statements`.

    Returns
    -------
    bool
        True if it has at least one STRING and, apart from the statement
        boundaries (NEWLINE, INDENT, DEDENT), nothing else.
    '''
    # Ignore the STATEMENT_BOUNDARY tokens; what's left must
    # be one or more STRING tokens
    body = [token for token in statement if token.type not in STATEMENT_BOUNDARY]
    return bool(body and all(token.type == tokenize.STRING for token in body))


def lines_of(source: str, path: str, warnings: list[str]) -> set[int]:
    """The code lines of a file, or all non-blank lines if it doesn't parse.

    Parameters
    ----------
    source
        The file's text.
    path
        Its name, for the warning.
    warnings
        Where a warning goes if the fallback was needed.

    Returns
    -------
    set of int
        Code line numbers; for a file the tokenizer rejects (work in
        progress, an unclosed string), every non-blank line.
    """
    try:
        return code_line_numbers(source)
    except (tokenize.TokenError, SyntaxError) as error:
        warnings.append(f"{path}: can't tokenize ({error}); counted its non-blank lines")
        return {n for n, line in enumerate(lines(source), 1) if line.strip()}


def lines(text: str) -> list[str]:
    r"""The lines of a text as git numbers them: split at "\n" only.

    str.splitlines also splits at a form feed, \r, \x1c-\x1e, \x85 and
    \u2028, so its line numbers drift from git's on files containing them.

    Parameters
    ----------
    text
        Any text.

    Returns
    -------
    list of str
        Its lines; a final newline leaves an empty last item, which is
        harmless here (a blank line is never code).

    Examples
    --------
    >>> lines("a = 1\x0c\nb = 2\n")
    ['a = 1\x0c', 'b = 2', '']
    """
    return text.split("\n")


def git(*args: str, root: Path | None = None) -> str:
    r"""Output of a git command.

    Parameters
    ----------
    *args
        The git arguments, e.g. "diff", "--name-only", base.
    root
        The repository root to run in; None runs in the current folder.

    Returns
    -------
    str
        What git printed, decoded as UTF-8 whatever the locale, and with
        no newline translation (a lone \r stays), exactly like `read`, so
        a file's old and new versions number their lines the same way.

    Raises
    ------
    subprocess.CalledProcessError
        If git fails (e.g. not a git repository, unknown branch); its
        stderr is bytes.
    FileNotFoundError
        If git isn't installed.
    """
    output = subprocess.run(["git", *args], cwd=root, capture_output=True, check=True)
    return output.stdout.decode("utf-8", "replace")


def read(path: Path) -> str:
    """A file's text as UTF-8 (Python's source encoding), or "" if missing.

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    str
        Its text; undecodable bytes are replaced, not fatal.
    """
    return path.read_bytes().decode("utf-8", "replace") if path.is_file() else ""


def old_source(root: Path, base: str, path: str) -> str:
    """The file as it was at base.

    Parameters
    ----------
    root
        The repository root.
    base
        The commit to compare with (where the branch left main).
    path
        The file at base, relative to the repository root.

    Returns
    -------
    str
        Its text at base. The file must have existed there: callers know
        from git's status (A, added) when it didn't, so a failure here is a
        real error and propagates.
    """
    return git("show", f"{base}:{path}", root=root)


def changed_line_numbers(
    root: Path, base: str, old_path: str, new_path: str
) -> tuple[set[int], set[int]]:
    """Lines removed and added in one file since base.

    Parameters
    ----------
    root
        The repository root.
    base
        The commit to compare with.
    old_path, new_path
        The file's path at base and now; they differ for a renamed file,
        and naming both lets git diff the old content against the new.

    Returns
    -------
    tuple of (set of int, set of int)
        Removed lines (numbered as in base) and added lines (numbered as
        on disk now).
    """
    removed: set[int] = set()
    added: set[int] = set()
    diff = git("diff", *DIFF_FLAGS, "-U0", base, "--", old_path, new_path, root=root)
    for line in lines(diff):
        if line.startswith("@@"):  # @@ -start,count +start,count @@
            old, new = line.split()[1:3]
            removed |= hunk_lines(old)
            added |= hunk_lines(new)
    return removed, added


def changed_files(root: Path, base: str) -> list[tuple[str, str, str]]:
    """The files changed since base, as (status, path at base, path now).

    Parameters
    ----------
    root
        The repository root.
    base
        The commit to compare with.

    Returns
    -------
    list of (str, str, str)
        One entry per file: git's status letter (A added, D deleted, M
        modified, R renamed, ...) and the two paths, the same except for a
        rename. Read with -z (NUL-separated), so spaces and non-ASCII
        names come through. A rename into or out of .py (a.py to a.txt)
        is split into a deletion and an addition: Python code disappeared
        or appeared, and only one side could be tokenized.
    """
    fields = git("diff", *DIFF_FLAGS, "--name-status", "-z", base, root=root).split("\0")
    pairs = []
    i = 0
    while i < len(fields) - 1:
        status = fields[i]
        if status[:1] in "RC":  # renamed or copied: status, old, new
            old, new = fields[i + 1], fields[i + 2]
            if old.endswith(".py") == new.endswith(".py"):
                pairs.append((status[0], old, new))
            else:
                pairs += [("D", old, old), ("A", new, new)]
            i += 3
        else:
            pairs.append((status, fields[i + 1], fields[i + 1]))
            i += 2
    return pairs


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
    warnings
        Files counted approximately, and why.
    """

    files: dict[str, int] = field(default_factory=dict)
    all_lines: int = 0
    warnings: list[str] = field(default_factory=list)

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

    Works from any folder inside the repository: paths are taken relative
    to its root. Stage moves (git mv, or git add -A on both paths), so git
    sees them as renames: an unstaged mv counts as a deletion of the old
    file and an untracked new one.

    Parameters
    ----------
    base_branch
        The branch to compare with; the comparison starts where the
        current branch left it (their merge base).

    Returns
    -------
    Report
        Changed code lines per file, all changed lines, and warnings.
    """
    root = Path(git("rev-parse", "--show-toplevel").strip())
    base = git("merge-base", base_branch, "HEAD", root=root).strip()
    untracked = git("ls-files", "--others", "--exclude-standard", "-z", root=root).split("\0")
    untracked = [path for path in untracked if path]
    report = Report()
    # "?" (untracked): a new file whose every line is added.
    entries = changed_files(root, base) + [("?", path, path) for path in untracked]
    for status, old_path, new_path in sorted(entries, key=lambda entry: entry[2]):
        if not new_path.endswith(".py"):
            continue
        new = read(root / new_path)
        removed: set[int]
        if status in ("A", "?"):  # new, tracked or not: every line is added
            old, removed, added = "", set(), set(range(1, len(lines(new)) + 1))
        else:
            old = old_source(root, base, old_path)
            removed, added = changed_line_numbers(root, base, old_path, new_path)
        count = len(removed & lines_of(old, old_path, report.warnings))
        count += len(added & lines_of(new, new_path, report.warnings))
        if count:
            report.files[new_path] = count
    # The whole diff, for reference: tracked changes plus new text files' lines.
    numstat = git("diff", *DIFF_FLAGS, "--numstat", base, root=root)
    report.all_lines = sum(
        int(n) for line in lines(numstat) for n in line.split()[:2] if n.isdigit()
    )
    for path in untracked:
        text = read(root / path)
        if text and "\0" not in text:  # binary files have no lines to count
            report.all_lines += len(lines(text.removesuffix("\n")))
    return report


def measure_or_exit(base: str) -> Report:
    """`measure`, with git's own error message instead of a traceback.

    Parameters
    ----------
    base
        The branch to compare with.

    Returns
    -------
    Report
        As from `measure`.

    Raises
    ------
    typer.Exit
        With code 1 if git is missing or fails: not a git repository, or no such branch
        (e.g. a CI checkout with only origin/main: try --base origin/main).
    """
    try:
        return measure(base)
    except FileNotFoundError as error:
        typer.echo("pr-size: git not found; is it installed and on PATH?", err=True)
        raise typer.Exit(1) from error
    except subprocess.CalledProcessError as error:
        message = error.stderr.decode("utf-8", "replace").strip()
        typer.echo(f"pr-size: git {error.cmd[1]} failed: {message}", err=True)
        if error.cmd[1] in ("rev-parse", "merge-base"):  # the first two calls
            typer.echo(f"Is this a git repository, and does the branch {base!r} exist?", err=True)
        raise typer.Exit(1) from error


app = typer.Typer(add_completion=False)
"""The `pr-size` command (one command, so no subcommand name to type)."""


# The docstring is the --help text; the options are documented by their
# help= texts, so no numpy Parameters section to repeat them (2026-12-09).
@app.command()
def main(
    base: Annotated[str, typer.Option(help="The branch to compare with.")] = DEFAULT_BASE,
    limit: Annotated[int, typer.Option(min=1, help="The agreed maximum PR size.")] = DEFAULT_LIMIT,
) -> None:
    """Changed code lines on this branch: the PR size that counts.

    Lines added and removed in .py files since the branch left the base
    branch, uncommitted changes and new files included. Blank lines,
    comments and docstrings don't count.
    """
    report = measure_or_exit(base)
    for warning in report.warnings:
        typer.echo(f"warning: {warning}", err=True)
    for path, count in report.files.items():
        print(f"{count:5d}  {path}")
    print(
        f"{report.total:5d}  code lines changed (limit ~{limit});"
        f" {report.all_lines} lines in the whole diff"
    )
