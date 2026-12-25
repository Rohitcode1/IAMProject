# IAM labs

Three working projects in identity and access management, built to show the
work rather than describe it: a lifecycle tool that talks to Okta, an access
review pack that turns entitlement data into something an auditor would accept,
and a time-bound privileged access design on AWS.

Each one runs from a terminal, needs no cloud account to try, and ships with
tests that pass without a tenant or credentials.

| Project | What it does | Stack | Try it |
| --- | --- | --- | --- |
| [okta-jml-automation](okta-jml-automation/) | Applies joiner, mover and leaver changes to Okta from a CSV, with dry-run and a JSON audit trail | Python, Okta API | `python3 -m okta_jml.cli --csv data/sample_lifecycle.csv --dry-run` |
| [access-review-pack](access-review-pack/) | Turns an entitlement export into a quarterly access review: orphaned access, dormancy, separation-of-duties conflicts, manager rollups | SQL, Python, Power BI | `python3 scripts/generate_review_pack.py --data data --out outputs --preview 3` |
| [aws-jit-privileged-access](aws-jit-privileged-access/) | Time-bound privileged access: an MFA-gated role with a one hour ceiling, session tags, guardrail checks and a CloudTrail audit | AWS IAM, boto3 | `python3 scripts/audit_sessions.py --from-file tests/fixtures/cloudtrail.json` |

Every project README has a Demo section with the real output of the command
above, pasted from an actual run, so you can see what it does before running
anything.

## 1. Joiner-mover-leaver automation on Okta

[`okta-jml-automation/`](okta-jml-automation/) · 10 tests

Most IAM work is this loop: someone joins, someone moves, someone leaves, and
access has to follow within the day. Doing it by hand is where access goes
wrong, and doing it badly is where audits go wrong.

The tool reads a CSV of HR changes and drives Okta: creates and activates a new
hire, adds them to the groups their role needs, works out the group diff when
someone moves and removes what the old role no longer needs, and on a leaver
ends live sessions before deactivating the account. Missing groups fail loudly
instead of being skipped, running the same file twice does not create a second
user, and every step writes a JSON line with the reason.

What to look at: `okta_jml/lifecycle.py` for the three paths,
`okta_jml/client.py` for the API client (retries, rate limits, pagination,
dry-run), and `tests/fake_okta.py` for the in-memory Okta the tests run against.

```bash
cd okta-jml-automation
python3 -m okta_jml.cli --csv data/sample_lifecycle.csv --dry-run   # no tenant needed
python3 -m unittest discover -s tests -t . -v
```

## 2. Access review pack

[`access-review-pack/`](access-review-pack/) · 11 tests

A quarterly access review is only worth anything if it shows, per person and
per entitlement, who has access, who approved it, when it was last used, and
what the reviewer decided.

The pack loads a tenant export into SQLite, runs six review queries and writes
an Excel workbook with a worklist, orphaned access (leavers who kept access),
dormant access, separation-of-duties conflicts, a privileged access inventory
and a per-manager rollup, plus a CSV per sheet and a summary. On the sample
tenant of 120 users, 24 applications and 544 grants it finds 26 grants held by
people who have left, 38 unused for 90 days or more, and 16 separation-of-duties
conflicts. A generated workbook is committed under `examples/`.

What to look at: `sql/queries/` for the six queries, each standalone and
readable, and `powerbi/` for the star schema and the DAX measures.

```bash
cd access-review-pack
python3 -m pip install -r requirements.txt
python3 scripts/generate_review_pack.py --data data --out outputs --preview 3
python3 -m unittest discover -s tests -t . -v
```

## 3. Just-in-time privileged access on AWS

[`aws-jit-privileged-access/`](aws-jit-privileged-access/) · 16 tests

Standing admin rights are how privileged access goes wrong: granted once for an
incident, kept for years, and impossible to explain afterwards.

This replaces them with access that is requested, time-limited, tied to a reason
and provable. A trust policy that only allows the JIT role to be assumed with
MFA, for at most an hour, with justification and ticket session tags. A baseline
deny on the everyday role so privileged actions are refused unless you are in
the JIT role. A request script that will not run without a reason, a ticket and
a duration inside 15 to 60 minutes. A session audit that lists who holds
elevated access right now, and a guardrail check that fails the build if anyone
raises the ceiling or drops the MFA condition.

What to look at: `iam/trust-policy-elevated-role.json` for the conditions,
`scripts/check_guardrails.py` for drift as a test, and
`scripts/audit_sessions.py` for the evidence side.

```bash
cd aws-jit-privileged-access
python3 -m pip install -r requirements.txt
python3 scripts/audit_sessions.py --from-file tests/fixtures/cloudtrail.json --role JIT-Privileged-Access
python3 scripts/check_guardrails.py --from-file tests/fixtures/role-ok.json
python3 -m unittest discover -s tests -t . -v
```

## How these are built

- **Tests run without credentials.** An in-memory Okta, a generated tenant, and
  stubbed AWS calls: 37 tests in total, no account needed for any of them.
- **Dry runs first.** The Okta tool and the AWS request script both refuse to
  change anything until you have seen what they would do.
- **The audit trail is the point.** Each project produces evidence: JSON lines
  per lifecycle change, a review workbook, a session report.
- **Limitations are written down.** Each README has a section saying what the
  project does not do, because a lab that claims to be production-ready is the
  first thing a reviewer distrusts.

## What these are not

They are labs, not deployments. There is no approval workflow in the Okta tool,
the AWS setup script attaches a placeholder admin policy that a real deployment
would narrow, and the sample tenants are invented. Each README says so in its
own words.

## About me

IAM engineer in Bengaluru, 1.7 years into identity and access management at
Cognizant: Okta administration, privileged accounts in ID Locker, access reviews
and the audit evidence behind them. These projects are me working through the
parts of the job I wanted to understand properly rather than operate from a
runbook.

- Portfolio: https://files.instinct.com/ghaxulj15v9e-rohit-kumar-iam-engineer-on-okta
- LinkedIn: https://www.linkedin.com/in/rohit-kumar-10a844212
- Email: rohitkumar20020717@gmail.com
