# Okta joiner-mover-leaver automation

Real output from this project, pasted from an actual run, is in [Demo](#demo).

A small tool that takes a CSV of HR changes and applies them to Okta: create and
activate a new hire, move someone between groups when they change role, and take
everything away when they leave. Every decision it makes is written to an audit
log, and it can run in dry-run mode so you can see exactly which API calls it
would make before it touches a live tenant.

Most IAM work is this loop. The tool exists to show the loop done properly:
idempotent, least-privilege by construction, and evidenced.

## What it does

| HR event | Okta actions |
| --- | --- |
| `joiner` | create the user, activate, add to each group in the row, skip the row if the user already exists |
| `mover` | update department and title, compare current groups with the new ones, add the difference, remove what the old role no longer needs |
| `leaver` | end live sessions first, remove every group membership, then deactivate |

Design decisions worth knowing:

- **Sessions end before deactivation.** A deactivated account with a live session
  is still a way in. The leaver path kills sessions first and the audit log keeps
  that order.
- **Joiners are idempotent.** Running the same file twice does not create a second
  user; the second run records `user_exists` and skips.
- **Missing groups fail loudly, not silently.** If a group name in the CSV does
  not exist in Okta, the run records `group_missing` for that group, grants
  nothing, and still completes the rest of the change. Nothing is invented.
- **Dry run by default in practice.** `--dry-run` performs no writes. With a token
  set it still reads the tenant, so the plan reflects who is really there.
- **Everything is audited.** One JSON line per event, with a run id, the mode
  (`dry_run` or `applied`), the person, the group, and the reason.

## Layout

```
okta_jml/
  client.py      Okta API client: retries, rate-limit handling, pagination, dry run
  lifecycle.py   joiner / mover / leaver logic
  audit.py       JSON Lines audit trail
  cli.py         command line entry point
data/
  sample_lifecycle.csv   six example changes
tests/
  fake_okta.py           in-memory Okta for tests
  test_lifecycle.py      10 tests, no network
```

## Run it

No tenant needed for a dry run:

```bash
python3 -m okta_jml.cli --csv data/sample_lifecycle.csv --dry-run
```

Output: the API calls it would make, one line per change, then a summary.

Against a real Okta org (a free [Okta Developer](https://developer.okta.com/signup/)
tenant is enough):

```bash
export OKTA_ORG_URL="https://dev-123456.okta.com"
export OKTA_API_TOKEN="00x..."          # Security > API > Tokens, read/write
python3 -m okta_jml.cli --csv data/sample_lifecycle.csv --audit-log logs/run.jsonl
```

Run the dry run first, read the calls, then drop `--dry-run`.

## The CSV

```csv
action,email,first_name,last_name,department,title,manager_email,groups,employee_id,reason
joiner,priya.nair@example.com,Priya,Nair,Finance,Financial Analyst,arun.mehta@example.com,Finance-Users;Okta-Everyone,EMP1042,new hire 06 Jan
mover,neha.gupta@example.com,Neha,Gupta,IAM,IAM Engineer,arun.mehta@example.com,IAM-Operators;Okta-Everyone,EMP0987,internal transfer
leaver,sunita.rao@example.com,Sunita,Rao,Contracting,Contract Analyst,arun.mehta@example.com,,EMP0664,contract ended
```

`groups` is semicolon-separated. For a mover it is the **full** target list: the
tool works out what to add and what to remove. For a leaver it is ignored.

## The audit log

```json
{"ts": "2026-12-25T03:55:22+00:00", "run_id": "20261225T035522Z", "mode": "applied",
 "event": "group_removed", "email": "sunita.rao@example.com", "group": "Sales-Users",
 "group_id": "00g0003", "basis": "leaver, all access removed"}
```

Events: `change_received`, `user_created`, `user_activated`, `user_updated`,
`group_added`, `group_removed`, `group_missing`, `user_exists`, `user_missing`,
`sessions_ended`, `user_deactivated`, `change_failed`.

That file is the answer to "prove this person lost access on their last day".

## Demo

Nothing in this section was typed by hand. It is the tool's own output, pasted
from a run on 25 December 2026.

### A dry run over the six sample changes

```bash
python3 -m okta_jml.cli --csv data/sample_lifecycle.csv --dry-run
```

```
  GET    /api/v1/users/priya.nair@example.com
  POST   /api/v1/users?activate=false
  POST   /api/v1/users/00u-dry-run/lifecycle/activate?sendEmail=false
  GET    /api/v1/groups?q=Finance-Users
  PUT    /api/v1/groups/00g-dry-run-Finance-Users/users/00u-dry-run
  GET    /api/v1/groups?q=Okta-Everyone
  PUT    /api/v1/groups/00g-dry-run-Okta-Everyone/users/00u-dry-run
  GET    /api/v1/groups?q=PowerBI-Viewers
  PUT    /api/v1/groups/00g-dry-run-PowerBI-Viewers/users/00u-dry-run
  GET    /api/v1/users/imran.sheikh@example.com
  POST   /api/v1/users?activate=false
  POST   /api/v1/users/00u-dry-run/lifecycle/activate?sendEmail=false
  GET    /api/v1/groups?q=Engineering-Users
  PUT    /api/v1/groups/00g-dry-run-Engineering-Users/users/00u-dry-run
  GET    /api/v1/groups?q=Okta-Everyone
  PUT    /api/v1/groups/00g-dry-run-Okta-Everyone/users/00u-dry-run
  GET    /api/v1/groups?q=AWS-ReadOnly
  PUT    /api/v1/groups/00g-dry-run-AWS-ReadOnly/users/00u-dry-run
  GET    /api/v1/users/neha.gupta@example.com
  POST   /api/v1/users/00u-dry-run
  GET    /api/v1/users/00u-dry-run/groups
  GET    /api/v1/groups?q=Engineering-Users
  PUT    /api/v1/groups/00g-dry-run-Engineering-Users/users/00u-dry-run
  GET    /api/v1/groups?q=IAM-Operators
  PUT    /api/v1/groups/00g-dry-run-IAM-Operators/users/00u-dry-run
  GET    /api/v1/groups?q=Okta-Everyone
  PUT    /api/v1/groups/00g-dry-run-Okta-Everyone/users/00u-dry-run
  GET    /api/v1/users/rahul.verma@example.com
  POST   /api/v1/users/00u-dry-run
  GET    /api/v1/users/00u-dry-run/groups
  GET    /api/v1/groups?q=Okta-Everyone
  PUT    /api/v1/groups/00g-dry-run-Okta-Everyone/users/00u-dry-run
  GET    /api/v1/groups?q=Sales-Users
  PUT    /api/v1/groups/00g-dry-run-Sales-Users/users/00u-dry-run
  GET    /api/v1/users/sunita.rao@example.com
  DELETE /api/v1/users/00u-dry-run/sessions
  GET    /api/v1/users/00u-dry-run/groups
  POST   /api/v1/users/00u-dry-run/lifecycle/deactivate
  GET    /api/v1/users/vikram.joshi@example.com
  DELETE /api/v1/users/00u-dry-run/sessions
  GET    /api/v1/users/00u-dry-run/groups
  POST   /api/v1/users/00u-dry-run/lifecycle/deactivate
applied  joiner  priya.nair@example.com
applied  joiner  imran.sheikh@example.com
applied  mover   neha.gupta@example.com
applied  mover   rahul.verma@example.com
applied  leaver  sunita.rao@example.com
applied  leaver  vikram.joshi@example.com

6 change(s), 42 API call(s), audit log: logs/audit.jsonl
summary: change_received=6, group_added=11, sessions_ended=2, user_activated=2, user_created=2, user_deactivated=2, user_updated=2
dry run: nothing was changed in Okta
```

No tenant, no token, and nothing changed: the tool walks the whole flow and
prints every call it would make.

### What the audit log records

Four lines from the log that run produced:

```bash
head -4 logs/audit.jsonl
```

```
{"ts": "2026-12-25T03:59:01+00:00", "run_id": "20261225T035901Z", "mode": "dry_run", "event": "change_received", "action": "joiner", "email": "priya.nair@example.com", "reason": "new hire 06 Jan", "groups": ["Finance-Users", "Okta-Everyone", "PowerBI-Viewers"]}
{"ts": "2026-12-25T03:59:01+00:00", "run_id": "20261225T035901Z", "mode": "dry_run", "event": "user_created", "email": "priya.nair@example.com", "user_id": "00u-dry-run", "profile": {"firstName": "Priya", "lastName": "Nair", "email": "priya.nair@example.com", "login": "priya.nair@example.com", "department": "Finance", "title": "Financial Analyst", "employeeNumber": "EMP1042", "managerId": "arun.mehta@example.com"}}
{"ts": "2026-12-25T03:59:01+00:00", "run_id": "20261225T035901Z", "mode": "dry_run", "event": "user_activated", "email": "priya.nair@example.com", "user_id": "00u-dry-run"}
{"ts": "2026-12-25T03:59:01+00:00", "run_id": "20261225T035901Z", "mode": "dry_run", "event": "group_added", "email": "priya.nair@example.com", "group": "Finance-Users", "group_id": "00g-dry-run-Finance-Users", "basis": "joiner profile"}
```

That is the file you hand an auditor: who, what, why, and whether it was applied
or only planned.

### The tests

```bash
python3 -m unittest discover -s tests -t . -v
```

```
test_audit_log_is_json_lines (tests.test_lifecycle.LifecycleTest) ... ok
test_dry_run_touches_nothing (tests.test_lifecycle.LifecycleTest) ... ok
test_joiner_creates_activates_and_grants_groups (tests.test_lifecycle.LifecycleTest) ... ok
test_joiner_is_idempotent (tests.test_lifecycle.LifecycleTest) ... ok
test_joiner_reports_missing_group_and_still_creates_user (tests.test_lifecycle.LifecycleTest) ... ok
test_leaver_ends_sessions_removes_access_then_deactivates (tests.test_lifecycle.LifecycleTest) ... ok
test_mover_adds_new_groups_and_removes_old_ones (tests.test_lifecycle.LifecycleTest) ... ok
test_mover_skips_unknown_user (tests.test_lifecycle.LifecycleTest) ... ok
test_offline_dry_run_plans_every_change (tests.test_lifecycle.LifecycleTest)
With no token there is no tenant to read, so every row is planned. ... ok
test_sample_file_parses (tests.test_lifecycle.LifecycleTest) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.106s

OK
```

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

Ten tests, no network and no tenant: an in-memory fake Okta
(`tests/fake_okta.py`) implements the endpoints the tool uses. They cover the
joiner path end to end, idempotency, a missing group, mover add/remove diffing,
the leaver ordering (sessions before deactivation), dry run making no changes,
offline planning, CSV parsing and the audit log format.

## Limitations, stated plainly

- One tenant at a time; no cross-tenant or multi-org support.
- Group names are the source of truth for access. A production build would read
  entitlement bundles or access profiles instead of trusting a CSV column.
- Movers keep any access that is not represented by a group (direct app
  assignments, for example). Okta assigns apps through groups by design, but a
  tenant with direct assignments needs a check for those.
- No approval step. In a real organisation a mover or leaver change is approved
  before it runs; this tool is the executor, not the workflow.
- Rate limiting is handled with backoff and `X-Rate-Limit-Reset`, not with a
  shared queue across concurrent runs.

## What this demonstrates

Lifecycle automation against a real identity provider's API, idempotent
operations, least privilege applied as a diff rather than a rewrite, an audit
trail an auditor would accept, dry-run safety, and tests that run without a
tenant.
