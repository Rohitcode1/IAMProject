# Access review pack

Real output from this project, pasted from an actual run, is in [Demo](#demo).

A quarterly user access review, built from data rather than from a spreadsheet
someone keeps by hand. It loads a tenant export into SQLite, runs six review
queries, and writes an Excel workbook, a CSV per query, and a short summary.

The point is the evidence. A review is only worth anything if it shows, per
person and per entitlement, who has access, who approved it, when it was last
used, and what the reviewer decided. This produces exactly that, and it can be
re-run every quarter against a fresh export.

## What it produces

| Sheet | Rows in the sample | What it answers |
| --- | --- | --- |
| UAR Worklist | 518 | every active grant, with reviewer decision columns to fill |
| Orphaned Access | 26 | leavers who still hold access |
| Dormant Access | 38 | access unused for 90+ days, or never used |
| SoD Conflicts | 16 | one person holding both halves of a toxic pair |
| Privileged Access | 22 | standing privileged entitlements and their holders |
| Manager Rollup | 13 | per-manager totals, the sheet a manager signs |

Outputs land in `outputs/`: `review_pack.xlsx`, six CSVs, `summary.md`. A copy of
the generated workbook, its summary and the orphaned-access sheet is committed
under `examples/`, so you can see the result without running anything.

## Run it

```bash
python3 -m pip install -r requirements.txt
python3 scripts/make_sample_data.py --out data        # only if you have no export
python3 scripts/generate_review_pack.py --data data --out outputs --as-of 2026-12-25
```

`--as-of` sets the review date, so a pack can be rebuilt for any quarter.
`--dormant-days` moves the dormancy line (default 90).

## Layout

```
sql/schema.sql              tables, keys, indexes
sql/queries/*.sql           the six review queries, readable and reusable
scripts/make_sample_data.py deterministic sample tenant (120 users, 24 apps, 544 grants)
scripts/generate_review_pack.py  load, query, write xlsx + csv + summary
powerbi/model.md            star schema and report pages
powerbi/measures.dax        the DAX measures
examples/                   a generated workbook, summary and one sheet
tests/test_review_pack.py   11 tests
```

The SQL is the substance. Each file is standalone: open it, read it, run it in
any SQL client. They are written for SQLite so the project runs with no server;
each file names the one date function to swap for PostgreSQL.

## Using it on a real tenant

The sample data is invented. To run it for real, export from your identity
provider into the five CSVs in `data/`:

- `users.csv`: user id, email, display name, department, title, manager id,
  status, start and termination dates.
- `applications.csv`, `entitlements.csv`: what the apps are and the roles inside
  them, with sensitivity marked `standard`, `sensitive` or `privileged`.
- `grants.csv`: who holds what, when it was granted, by whom, when it was last
  used, and whether it is active.
- `sod_rules.csv`: the toxic pairs your control framework already defines.

From Okta that is the Users API plus each app's assignments; from a
governance tool it is the entitlement and assignment export. The column names
are the contract, so a small export script is all that stands between the tool
and a real quarter.

## Why the queries are shaped this way

- **Orphaned access is its own sheet, not a filter on the worklist.** Leavers
  with live access are the finding that fails an audit, so they get a page a
  manager cannot miss.
- **Dormancy is measured from last use, not from grant date.** A grant created
  two years ago and used last week is fine. A grant created last month and never
  used is not.
- **SoD is a pair, not a count.** The sheet names both entitlements and both
  grant dates, because the reviewer has to decide which half to remove.
- **The manager rollup sums to the worklist.** If those two disagree, the review
  is incomplete, and the tests check the arithmetic.
- **Reviewer decision columns ship empty.** The tool assembles the evidence; a
  human makes the call. Pretending otherwise is how reviews become theatre.

## Demo

Pasted from a real run on 25 December 2026.

### Build the pack

```bash
python3 scripts/generate_review_pack.py --data data --out outputs --as-of 2026-12-25 --preview 3
```

```

Orphaned Access: first 3 of 26 rows
user_id  user_name   email                     status      termination_date  days_since_termination  application  entitlement_name  sensitivity  grant_id  granted_at  last_used 
---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
U0076    Karan Bose  karan.bose76@example.com  terminated  2026-09-11        105                     Splunk       Search-User       standard     GR00505   2026-04-17  2026-07-03
U0076    Karan Bose  karan.bose76@example.com  terminated  2026-09-11        105                     NetSuite     Viewer            standard     GR00507   2025-06-02  2026-07-07
U0076    Karan Bose  karan.bose76@example.com  terminated  2026-09-11        105                     Finance ERP  Journal-Approver  sensitive    GR00504   2026-04-23  2026-08-15

SoD Conflicts: first 3 of 16 rows
rule_id  rule_name                                   risk                             user_id  user_name     department   manager                 entitlement_a           entitlement_b                  a_granted_at  b_granted_at  a_last_used  b_last_used
-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
SOD01    Finance ERP: AP-Clerk with Payment-Release  Create a payment and release it  U0097    Ananya Sethi  Engineering  Neha Gupta              Finance ERP / AP-Clerk  Finance ERP / Payment-Release  2026-06-17    2025-05-08    2026-12-05   2026-11-16 
SOD01    Finance ERP: AP-Clerk with Payment-Release  Create a payment and release it  U0018    Manoj Iyer    Finance      Aarav Nair              Finance ERP / AP-Clerk  Finance ERP / Payment-Release  2025-07-07    2025-05-27    2026-12-13   2026-11-23 
SOD01    Finance ERP: AP-Clerk with Payment-Release  Create a payment and release it  U0005    Sunita Verma  Sales        (no manager on record)  Finance ERP / AP-Clerk  Finance ERP / Payment-Release  2026-03-10    2025-12-05    2026-11-25   2026-11-26 
wrote outputs/review_pack.xlsx
  uar_worklist: 518 rows
  orphaned_access: 26 rows
  dormant_access: 38 rows
  sod_conflicts: 16 rows
  privileged_access: 22 rows
  manager_rollup: 13 rows
```

What the sample run found: 518 active grants in the worklist, 26 of them held by
people who have left, 38 unused for 90 days or more, 16 separation-of-duties
conflicts across five rules, and 22 privileged entitlements to review.

### The workbook it writes

`examples/review_pack.xlsx` is that run's output, committed as it came out: a
Summary sheet, then one sheet per query with the header row frozen, filters on,
and privileged rows shaded. `examples/summary.md` is the same counts as text,
and `examples/orphaned_access.csv` is the orphaned-access sheet as data, which
is what a manager actually gets sent.

### The tests

```bash
python3 -m unittest discover -s tests -t . -v
```

```
test_all_tables_load (tests.test_review_pack.ReviewPackTest) ... ok
test_csv_exports_match_workbook (tests.test_review_pack.ReviewPackTest) ... ok
test_dormant_access_respects_threshold (tests.test_review_pack.ReviewPackTest) ... ok
test_dormant_threshold_changes_the_answer (tests.test_review_pack.ReviewPackTest) ... ok
test_manager_rollup_covers_every_active_user_once (tests.test_review_pack.ReviewPackTest) ... ok
test_orphaned_access_is_only_leavers (tests.test_review_pack.ReviewPackTest) ... ok
test_privileged_rollup_matches_grant_count (tests.test_review_pack.ReviewPackTest) ... ok
test_sod_conflicts_hold_both_entitlements (tests.test_review_pack.ReviewPackTest) ... ok
test_summary_counts_are_internally_consistent (tests.test_review_pack.ReviewPackTest) ... ok
test_workbook_has_every_sheet_with_data (tests.test_review_pack.ReviewPackTest) ... ok
test_worklist_excludes_leavers_and_never_duplicates (tests.test_review_pack.ReviewPackTest) ... ok

----------------------------------------------------------------------
Ran 11 tests in 0.296s

OK
```

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

Eleven tests: the tables load, orphaned rows are all terminated users, the
dormancy threshold is respected and changes the answer when moved, SoD rows hold
both entitlements, the worklist never duplicates a user and entitlement pair, the
privileged rollup matches the underlying grant count, the manager rollup covers
active users only, the workbook has every sheet with data, the CSVs exist, and
the summary counts match the queries.

## Limitations

- SQLite for portability. The queries are plain SQL and the README names the one
  function to change for PostgreSQL.
- No reviewer workflow. Decisions come back as a filled spreadsheet, not as
  approvals routed through the tool.
- The sample tenant is invented. The numbers in this README describe the sample,
  not any real organisation.
- Sensitivity is a column someone maintains. A real deployment would pull it
  from the application inventory.

## What this demonstrates

Turning raw entitlement data into the artefact an auditor asks for: SQL that
answers the four questions every access review asks (who has what, is it still
needed, is it used, is it a conflict), a workbook a manager can sign, and a
Power BI model for the trend view.
