# SQL formatters

Which SQL formatter a repository uses, and why. Written 2026-12-14 for
supplier-shortlist (Supabase migrations and pgTAP tests), the only repository
with SQL files so far.

## Choice so far

**prettier-plugin-sql** (it uses `sql-formatter`, with `language: postgresql`)
in supplier-shortlist. The repository already runs Prettier in `make format`,
`make format-check` and CI, so SQL formatting needs one dev dependency and a
few lines of Prettier config, no new tool.

**Switch to SQLFluff when** a repository without Node (a Python one) needs SQL
formatting, or two or more repositories have SQL: then one shared tool and one
shared config are worth its setup. A formatter only changes layout, so
switching means a single reformat commit.

## The options

| Tool                                                     | What it is                                                                      | Good                                                                                                                      | Watch out                                                                                                                |
| -------------------------------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| [prettier-plugin-sql](https://github.com/un-ts/prettier) | Prettier plugin built on `sql-formatter`                                        | Same commands and CI step as the rest of a JS repository; fast                                                            | Token-based, not a full parser: unusual Postgres syntax can come out awkward. Needs Node, so not for Python repositories |
| [SQLFluff](https://sqlfluff.com)                         | Python linter and formatter (`sqlfluff fix`, `sqlfluff lint`), Postgres dialect | Runs anywhere with `uvx sqlfluff …`, any repository language; parses the SQL; lint rules; one `.sqlfluff` config to share | Slow on many files; the default rules are noisy, so start with layout and capitalisation rules only                      |
| [pgFormatter](https://github.com/darold/pgFormatter)     | Perl, `pg_format`, Postgres only                                                | Knows Postgres syntax well                                                                                                | No check mode (CI has to diff its output); needs Perl                                                                    |

## Limits of all of them

- SQL inside dollar quotes (`$$ … $$`) is a string, so it stays as written:
  pgTAP calls like `throws_ok($$ insert … $$, …)` and function bodies in
  migrations aren't formatted inside.
- Reformatting migrations that are already applied changes their text, not
  their version. Supabase tracks migrations by version (the file name's
  timestamp); check with `supabase db push --dry-run` the first time.

## If SQLFluff is adopted

- Add a `.sqlfluff` to the Copier template (`template/`), so new repositories
  get the same rules, and `make sql-format` / `make sql-check` targets that
  run `uvx sqlfluff fix` / `uvx sqlfluff lint`.
- Pin the version (`uvx sqlfluff@<version>`), like the other tools here.
