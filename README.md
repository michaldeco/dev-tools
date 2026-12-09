# dev-tools

Shared development tools for my repositories, so each repository uses the
same version of a tool instead of its own drifting copy.

Planned:

- `pr-size`: changed code lines on a branch, the PR size that counts
  (docs, comments and docstrings don't).
- A project template (Copier): the standard linters, checks and Makefile
  for a new repository, kept in sync with `copier update`.

## Developing

```sh
make validate   # lint, format check, type check, tests
make format     # fix formatting
make            # list all commands
```
