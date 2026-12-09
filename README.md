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

## Planned

- A project template (Copier): the standard linters, checks and Makefile
  for a new repository, kept in sync with `copier update`.
- TypeScript support in `pr-size`.

## Developing

```sh
make validate   # lint, format check, type check, tests
make format     # fix formatting
make            # list all commands
```
