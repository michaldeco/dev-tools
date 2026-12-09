"""The project template: render it, then run the generated project's checks.

The fast tests run the checks with this repository's own tools, so they
need no network; `make test-template` also installs a generated project
with uv and runs its `make validate`, as a new project would.
"""

import os
import subprocess
import sys
from pathlib import Path

import copier
import pytest

REPO = Path(__file__).parent.parent

# render() uses the template as it is now, uncommitted edits included, on purpose.
pytestmark = pytest.mark.filterwarnings("ignore:Dirty template changes included automatically")

ANSWERS = {
    "project_name": "parcel-tracker",
    "description": "Tracks parcels.",
    "python_version": "3.14",
}
"""A typical new project; package_name and author_name take their defaults."""


def render(destination: Path, **answers: str) -> Path:
    """Generate a project from the template as it is now, uncommitted edits included.

    Parameters
    ----------
    destination
        An empty folder for the project.
    **answers
        Answers that replace those in ANSWERS.

    Returns
    -------
    Path
        The destination.
    """
    copier.run_copy(
        str(REPO),
        destination,
        data=ANSWERS | answers,
        defaults=True,
        vcs_ref="HEAD",
        quiet=True,
    )
    return destination


def unrendered(root: Path) -> list[str]:
    """The files under root that still contain Jinja markup.

    A typo in a template ({{ projct_name }}) or a file that should have
    been a .jinja one leaves "{{" or "{%" in the generated project.

    Parameters
    ----------
    root
        A generated project.

    Returns
    -------
    list of str
        Their paths relative to root, sorted; empty if all is rendered.
    """
    broken = []
    for path in root.rglob("*"):
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue  # binary (a .pyc, an image): no template text in it
            if "{{" in text or "{%" in text:
                broken.append(path.relative_to(root))

    return sorted(map(str, broken))


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """One generated project, shared by the fast tests (they only read it)."""
    return render(tmp_path_factory.mktemp("generated"))


def check(project: Path, *command: str) -> None:
    """Run a tool from this environment inside the project; fail with its output.

    Parameters
    ----------
    project
        The generated project, the working folder.
    *command
        The tool's module and arguments, e.g. "ruff", "check", ".".
    """
    env = os.environ | {"PYTHONPATH": "src", "MYPYPATH": "src"}
    result = subprocess.run(
        [sys.executable, "-m", *command], cwd=project, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_unrendered_finds_leftover_markup(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("Hello {{ name }}\n")
    (tmp_path / "b.toml").write_text("{% if x %}y{% endif %}\n")
    (tmp_path / "c.py").write_text("x = {'a': 1}\n")
    (tmp_path / "d.pyc").write_bytes(b"\xff\xfe{{")
    assert unrendered(tmp_path) == ["b.toml", "docs/a.md"]


def test_everything_is_rendered(tmp_path):
    # Its own project: the shared one gets caches (.pyc) from the checks.
    project = render(tmp_path)
    assert unrendered(project) == []
    assert (project / "src" / "parcel_tracker" / "__init__.py").read_text() == (
        '"""Tracks parcels."""\n'
    )


def test_the_docs_skeletons_name_the_project(project):
    for doc in ("README.md", "docs/PLAN.md", "docs/ARCHITECTURE.md"):
        assert "parcel-tracker" in (project / doc).read_text(encoding="utf-8")


def test_the_answers_are_saved_for_copier_update(project):
    answers = (project / ".copier-answers.yml").read_text()
    assert "project_name: parcel-tracker" in answers and "_src_path:" in answers


@pytest.mark.parametrize(
    "command",
    [
        ("ruff", "check", "."),
        ("black", "--check", "."),
        ("interrogate", "src"),
        ("mypy",),
        ("pytest", "-q", "-p", "no:cacheprovider"),
    ],
    ids=lambda command: command[0],
)
def test_the_generated_project_passes_its_own_checks(project, command):
    check(project, *command)


def test_a_package_name_unlike_the_project_name(tmp_path):
    project = render(tmp_path, package_name="tracker")
    assert (project / "src" / "tracker" / "__init__.py").is_file()
    assert 'module-name = "tracker"' in (project / "pyproject.toml").read_text()


@pytest.mark.parametrize(
    "answers",
    [
        {"package_name": "parcel-tracker"},
        {"package_name": "class"},
        {"project_name": "Parcel.Tracker"},
        {"project_name": "import"},
        {"description": 'A "smart" tracker'},
        {"author_name": "C:\\me"},
    ],
    ids=["hyphen", "keyword", "project-dot", "project-keyword", "quote", "backslash"],
)
def test_answers_that_would_break_the_project_are_refused(tmp_path, answers):
    with pytest.raises(ValueError):
        render(tmp_path, **answers)


@pytest.mark.slow
def test_a_new_project_validates_as_its_owner_would(tmp_path):
    project = render(tmp_path)
    # dev-tools from this checkout, not GitHub's main: test what is being
    # changed. The other packages still come from PyPI (network).
    pyproject = project / "pyproject.toml"
    github = '{ git = "https://github.com/michaldeco/dev-tools" }'
    text = pyproject.read_text(encoding="utf-8")
    assert github in text
    pyproject.write_text(text.replace(github, f'{{ path = "{REPO}" }}'), encoding="utf-8")
    subprocess.run(["uv", "sync", "-q"], cwd=project, check=True)
    subprocess.run(["make", "validate"], cwd=project, check=True)
