# SQL formatters

Which SQL formatter a repository uses, and why. Written 2026-12-14 for
supplier-shortlist (Supabase migrations and pgTAP tests), the only repository
with SQL files so far.

## Choice so far

**prettier-plugin-sql-cst** in supplier-shortlist. The repository already runs
Prettier in `make format`, `make format-check` and CI, so SQL formatting needs
one dev dependency and a few lines of Prettier config, no new tool:

```json
{
  "plugins": ["prettier-plugin-sql-cst"],
  "overrides": [
    {
      "files": "*.sql",
      "options": {
        "parser": "postgresql",
        "sqlKeywordCase": "lower",
        "sqlLiteralCase": "lower",
        "sqlTypeCase": "lower",
        "sqlCanonicalSyntax": false
      }
    }
  ]
}
```

The first pick, **prettier-plugin-sql**, was tried and dropped the same day:
it formats by tokens and garbled Postgres DDL (`grant` and `execute` on
separate lines, policies as nested blocks, end-of-line comments moved to the
next line).

**Switch to SQLFluff when** a repository without Node (a Python one) needs SQL
formatting, or two or more repositories have SQL: then one shared tool and one
shared config are worth its setup. Also when prettier-plugin-sql-cst keeps
failing on new syntax; one such failure so far: pgTAP's `is()` has to be
written `"is"(...)` (see the quirks below). A formatter only changes layout,
so switching means a single reformat commit.

## The options

| Tool                                                                       | What it is                                                                      | Good                                                                                                                      | Watch out                                                                                                                        |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| [prettier-plugin-sql-cst](https://github.com/nene/prettier-plugin-sql-cst) | Prettier plugin with its own SQL parser                                         | Same commands and CI step as the rest of a JS repository; parses the SQL, so DDL and policies come out clean              | Postgres support marked experimental: pin the version, keep `sqlCanonicalSyntax` off. Needs Node, so not for Python repositories |
| [prettier-plugin-sql](https://github.com/un-ts/prettier)                   | Prettier plugin built on `sql-formatter`                                        | Same commands as above; many dialects                                                                                     | Token-based, not a parser: garbles Postgres DDL (tried, dropped)                                                                 |
| [SQLFluff](https://sqlfluff.com)                                           | Python linter and formatter (`sqlfluff fix`, `sqlfluff lint`), Postgres dialect | Runs anywhere with `uvx sqlfluff …`, any repository language; parses the SQL; lint rules; one `.sqlfluff` config to share | Slow on many files; the default rules are noisy, so start with layout and capitalisation rules only                              |
| [pgFormatter](https://github.com/darold/pgFormatter)                       | Perl, `pg_format`, Postgres only                                                | Knows Postgres syntax well                                                                                                | No check mode (CI has to diff its output); needs Perl                                                                            |

## prettier-plugin-sql-cst quirks

- **pgTAP's `is()` must be written `"is"(...)`** (open issue, found
  2026-12-15 in supplier-shortlist with prettier-plugin-sql-cst 0.26.2 /
  sql-parser-cst 0.46.1). A bare `is` parses as the keyword (`x is null`),
  and the file fails to format. Postgres itself runs a bare
  `select is(1, 1, '…')`, and SQLFluff parses it. Why it matters: `is()` is
  pgTAP's most-used check, the quoted form looks like a mistake to readers,
  and every test author has to learn the rule (supplier-shortlist explains
  it in a comment at the top of each test file). Decided 2026-12-15: it
  counts as one more reason to switch to SQLFluff (see "Choice so far");
  until then the quoted form stays. Not taken: an upstream report (no issue
  in nene/sql-parser-cst or nene/prettier-plugin-sql-cst on 2026-12-15; the
  smallest failing case is `select is(1, 1);`), and leaving the tests out of
  Prettier, which would give up formatting for all of them over one name.
- A blank line after an end-of-line comment is dropped: put such comments on
  their own line.
- SQL inside `$$ … $$` strings (pgTAP's `throws_ok($$ insert … $$, …)`) stays
  as written; bodies of `language sql` functions are formatted.
- Syntax it can't parse can be fenced with `/* sql-parser-cst-disable */` …
  `/* sql-parser-cst-enable */`.

## Reformatting migrations

Reformatting a migration that is already applied changes its text, not its
version, and Supabase tracks migrations by version (the file name's
timestamp), so it isn't run again. To prove a reformat changed nothing,
compare the schema built from the old and the new files:

```sh
pg_dump --schema-only --schema=public "$DB_URL" > before.sql   # old files
supabase db reset                                              # new files
pg_dump --schema-only --schema=public "$DB_URL" > after.sql
diff before.sql after.sql   # only \restrict tokens and pg_attver numbers may differ
```

## If SQLFluff is adopted

- Add a `.sqlfluff` to the Copier template (`template/`), so new repositories
  get the same rules, and `make sql-format` / `make sql-check` targets that
  run `uvx sqlfluff fix` / `uvx sqlfluff lint`.
- Pin the version (`uvx sqlfluff@<version>`), like the other tools here.
