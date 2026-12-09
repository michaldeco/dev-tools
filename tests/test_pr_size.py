import os
import textwrap

import pytest
import typer
from typer.testing import CliRunner

from dev_tools import pr_size
from dev_tools.pr_size import Report, app, code_line_numbers, git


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


def test_a_string_that_starts_a_longer_statement_is_code():
    source = '''\
        """SELECT a
        FROM t
        """.format(x)
        '''
    assert code_lines(source) == [1, 2, 3]


def test_a_docstring_in_two_concatenated_parts_is_not_code():
    source = """\
        def f():
            "Part one, " "part two."  # a comment after it
            return 1
        """
    assert code_lines(source) == [1, 3]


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


def test_every_option_has_a_help_text():
    options = [param for param in typer.main.get_command(app).params if param.name != "help"]
    assert {param.name for param in options} == {"base", "limit"}
    assert all(param.help for param in options)  # type: ignore[attr-defined]


def test_the_help_page_works():
    result = run("--help")
    assert result.exit_code == 0 and "--limit" in result.output


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repository with one commit on main, checked out on a branch."""
    monkeypatch.chdir(tmp_path)
    # Not the developer's git config (commit signing, hooks, colours).
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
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


def test_it_counts_the_same_from_a_subfolder(repo):
    (repo / "pkg").mkdir()
    (repo / "pkg" / "mod.py").write_text("a = 1\n")
    (repo / "app.py").write_text('"""The app."""\n\nx = 1\ny = 2\nz = 3\n')
    os.chdir(repo / "pkg")
    out = run().output
    assert "    1  app.py" in out and "    1  pkg/mod.py" in out


def test_odd_file_names_and_binary_files_are_handled(repo):
    (repo / "my module.py").write_text("a = 1\n")
    (repo / "zpráva.py").write_text("b = 'á'\n")
    (repo / "photo.png").write_bytes(b"\x89PNG\0\xff\xfe")
    out = run().output
    assert "    1  my module.py" in out and "    1  zpráva.py" in out
    assert "    2  code lines changed" in out


def test_a_colour_forcing_git_config_changes_nothing(repo):
    git("config", "color.ui", "always")
    (repo / "app.py").write_text('"""The app."""\n\nx = 1\ny = 2\nz = 3\n')
    assert "    1  app.py" in run().output


def test_a_renamed_file_counts_only_its_changes(repo):
    git("mv", "app.py", "core.py")
    (repo / "core.py").write_text('"""The app."""\n\nx = 1\ny = 2\nz = 3\n')
    git("commit", "-qam", "rename")
    assert "    1  core.py" in run().output


def test_a_file_that_does_not_tokenize_is_counted_with_a_warning(repo):
    (repo / "wip.py").write_text('x = """unfinished\n\ny = 2\n')
    result = CliRunner().invoke(app, [])
    assert result.exit_code == 0
    assert "    2  wip.py" in result.stdout
    assert "wip.py: can't tokenize" in result.stderr


def test_a_missing_base_branch_is_explained(repo):
    result = CliRunner().invoke(app, ["--base", "nope"])
    assert result.exit_code == 1
    assert "does the branch 'nope' exist?" in result.stderr


def test_a_rename_out_of_python_counts_the_code_removed(repo):
    git("mv", "app.py", "app.txt")
    git("commit", "-qm", "not Python any more")
    assert "    2  app.py" in run().output  # x = 1 and y = 2 are gone


def test_line_numbers_agree_with_git_despite_a_form_feed(repo):
    # Doesn't tokenize, so non-blank lines count; \x0c must not shift them.
    (repo / "app.py").write_text('a = 1\n\x0c\nx = """\n\ny = 2\n')
    # y = 2 is unchanged; removed: x = 1, added: a = 1 and x = """.
    assert "    3  app.py" in run().output


def test_a_lone_carriage_return_does_not_shift_old_lines(repo):
    git("switch", "-q", "main")
    (repo / "cr.py").write_bytes(b"# x\ry\n\nc = 2\n")
    git("add", "cr.py")
    git("commit", "-qm", "cr")
    git("switch", "-q", "feature")
    git("merge", "-q", "main")
    (repo / "cr.py").write_bytes(b"# x\ry\n\nc = 3\n")
    assert "    2  cr.py" in run().output  # c = 2 removed, c = 3 added


def test_a_missing_git_is_explained(repo, monkeypatch):
    monkeypatch.setenv("PATH", "")
    result = CliRunner().invoke(app, [])
    assert result.exit_code == 1
    assert "git not found" in result.stderr
