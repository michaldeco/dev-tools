# dev-tools

Shared development tools for my repositories, so each repository uses the
same version of a tool instead of its own drifting copy.

## pr-size

Changed code lines on a branch: the PR size that counts. Lines added and
removed in .py files since the branch left `main`, uncommitted changes and
new files included. Blank lines, comments and docstrings don't count, nor
do docs or config, so explaining code never makes a PR "too big".

```sh
uv add --dev git+https://github.com/michaldeco/dev-tools
uv run pr-size                       # against main, limit ~200
uv run pr-size --base develop --limit 300
```

```
   37  src/order_bot/worker.py
   18  tests/test_worker.py
   55  code lines changed (limit ~200); 140 lines in the whole diff
```

In a Makefile: `loc: ; uv run pr-size`.

## power-boost

Performance power profile on a Linux laptop (with TLP) while the CPU is under
sustained load, balanced again afterwards. Optional; runs as a systemd user
service. Setup, usage and limits: [docs/power-boost.md](docs/power-boost.md).

## Project template

A new Python project with the standard settings already in place:
ruff (with numpy docstring rules), black, mypy, pytest with doctests,
interrogate at 100%, a Makefile (`make validate`, `make loc`), a network
guard for tests, `.env.example`, and skeletons of the README,
`docs/PLAN.md` and `docs/ARCHITECTURE.md`.

```sh
uvx copier copy gh:michaldeco/dev-tools my-project   # asks a few questions
cd my-project && git init -b main && uv sync && make validate
```

Later template changes reach a project with `uvx copier update` (it reads
`.copier-answers.yml`). It merges them with the project's own edits, and
marks a conflict where both changed the same lines.

## Notes

- [SQL formatters](docs/sql-formatters.md): which one a repository uses, and
  when to switch to a shared one.

## Planned

- TypeScript support in `pr-size`.

## Developing

```sh
make validate        # lint, format check, type check, tests
make test-template   # also install a generated project and run its checks (network)
make format          # fix formatting
make                 # list all commands
```
