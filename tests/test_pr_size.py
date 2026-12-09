import re
import subprocess
import textwrap

import pytest
from typer.testing import CliRunner

from dev_tools import pr_size
from dev_tools.pr_size import Report, app, code_line_numbers


def code_lines(source):
    return sorted(code_line_numbers(textwrap.dedent(source)))


def test_docstrings_comments_and_blanks_are_not_code():
    source = '''\
        """Module docstring."""

        # A comment.
        class Order:
            """Class docstring,
            over two lines."""

            def total(self):
                """Function docstring."""
                return 1  # a comment after code
        '''
    assert code_lines(source) == [4, 8, 10]


def test_a_statement_over_several_lines_counts_every_line():
    source = """\
        total = sum(
            [1, 2],  # a comment inside the brackets
        )
        """
    assert code_lines(source) == [1, 2, 3]


def test_a_string_that_is_a_value_is_code():
    source = '''\
        message = (
            "an order"
        )
        query = """
        SELECT 1
        """
        '''
    assert code_lines(source) == [1, 2, 3, 4, 5, 6]


def run(*args):
    return CliRunner().invoke(app, list(args))


@pytest.fixture
def measured(monkeypatch):
    """Replace the git work: record which base branch was asked for."""
    bases = []

    def measure(base):
        bases.append(base)
        return Report()

    monkeypatch.setattr(pr_size, "measure", measure)
    return bases


def test_the_options_default_to_main_and_200(measured):
    result = run()
    assert measured == ["main"] and "(limit ~200)" in result.output


def test_the_options_can_be_changed(measured):
    result = run("--base", "develop", "--limit", "300")
    assert measured == ["develop"] and "(limit ~300)" in result.output


def test_a_limit_must_be_a_positive_number(measured):
    assert run("--limit", "many").exit_code != 0
    assert run("--limit", "0").exit_code != 0
    assert measured == []


def option_help(output, option):
    """The words in --help's row for an option, without its name, type and default."""
    row = next(line for line in output.splitlines() if f"{option} " in line)
    row = row.replace(option, "").replace("│", "")
    # The type (<str>, <int range>), the default and a range like [x>=1].
    return re.sub(r"<[^>]*>|\[[^\]]*\]", "", row).strip()


def test_the_help_explains_both_options():
    result = CliRunner().invoke(app, ["--help"], env={"COLUMNS": "200"})
    assert result.exit_code == 0
    assert option_help(result.output, "--base")
    assert option_help(result.output, "--limit")


def git(*args):
    subprocess.run(["git", *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repository with one commit on main, checked out on a branch."""
    monkeypatch.chdir(tmp_path)
    for name, value in [("NAME", "Test"), ("EMAIL", "test@example.com")]:
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)
    git("init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text('"""The app."""\n\nx = 1\ny = 2\n')
    (tmp_path / "README.md").write_text("Hello\n")
    git("add", ".")
    git("commit", "-q", "-m", "start")
    git("switch", "-q", "-c", "feature")
    return tmp_path


def test_only_changed_code_lines_count(repo):
    # Edited: y removed (1), z added (1), a comment and a docstring added (0).
    edited = '"""The app."""\n\nx = 1\n# why z\nz = 3\n\n\ndef f():\n    """F."""\n'
    (repo / "app.py").write_text(edited)
    git("commit", "-qam", "edit")
    (repo / "new.py").write_text("a = 1\nb = 2\n")  # untracked: 2
    (repo / "README.md").write_text("Hello\nMore docs\n")  # not Python: 0
    out = run().output
    assert "    3  app.py" in out  # y, z and the def line
    assert "    2  new.py" in out
    assert "    5  code lines changed (limit ~200)" in out


def test_no_changes_count_zero(repo):
    out = run("--limit", "150").output
    assert "    0  code lines changed (limit ~150); 0 lines in the whole diff" in out
