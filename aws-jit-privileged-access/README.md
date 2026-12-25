# Just-in-time privileged access on AWS

Real output from this project, pasted from an actual run, is in [Demo](#demo).

Standing admin rights are the usual way privileged access goes wrong: someone
needs it once, the role never gets taken away, and two years later nobody can
say who can delete a bucket. This project replaces that with access that is
requested, time-limited, tied to a reason, and provable afterwards.

Four pieces:

1. **A role you can only reach for an hour**, and only with MFA.
2. **A trust policy that requires a justification and a ticket**, so every
   session says why it happened.
3. **A baseline deny** on the everyday role, so privileged actions are refused
   unless you are in the JIT role.
4. **A guardrail check and a session audit**, so drift and unauthorised use show
   up instead of waiting to be discovered.

## How it works

```
 engineer role (IAM-Engineer)                     JIT-Privileged-Access
 ┌───────────────────────────┐                    ┌────────────────────────┐
 │ policy-jit-request.json   │  sts:AssumeRole    │ trust policy:          │
 │  allow AssumeRole  ───────┼───────────────────>│  MFA present           │
 │  only with MFA            │  + session tags    │  MFA age <= 1h         │
 │  only <= 3600s            │  justification     │  PrincipalTag team=iam │
 │ policy-baseline-deny.json │  ticket            │  RequestTag required   │
 │  deny privileged actions  │                    │ MaxSessionDuration 1h  │
 └───────────────────────────┘                    └────────────────────────┘
                                                             │
                                              CloudTrail AssumeRole events
                                                             │
                                                  audit_sessions.py report
```

The engineer's normal role cannot do privileged things at all. To do one, they
assume the JIT role with MFA, a reason and a ticket, for at most an hour. The
session ends on its own, and CloudTrail keeps the record of who asked, why, and
for how long.

## Files

```
iam/trust-policy-elevated-role.json   who may assume the role, and under what conditions
iam/policy-jit-request.json           what the engineer role may do (AssumeRole + TagSession)
iam/policy-baseline-deny.json         explicit deny of privileged actions on the day role
iam/role-config.json                  the one hour ceiling, in one place
scripts/setup.sh                      create the role and attach the policies with the AWS CLI
scripts/request_access.py             request a session, with reason, ticket, MFA
scripts/audit_sessions.py             every session in a window: who, why, still active?
scripts/check_guardrails.py           fails if the role stops enforcing its own rules
docs/architecture.md                  the design and the control mapping
tests/                                16 tests, no AWS account needed
```

## Use it

Request access:

```bash
python3 scripts/request_access.py \
    --role arn:aws:iam::111122223333:role/JIT-Privileged-Access \
    --reason "INC0012345: reset a stuck IAM sync" \
    --ticket INC0012345 \
    --duration 3600 \
    --mfa-serial arn:aws:iam::111122223333:mfa/rohit \
    --mfa-code 123456 \
    --write-credentials /tmp/jit.credentials --profile-name jit
```

What a granted request prints (this needs a real account, so the run in Demo
shows the paths that work without one):

```
granted  arn:aws:sts::111122223333:assumed-role/JIT-Privileged-Access/jit-session
expires  2026-12-25T05:00:00+00:00  (60 minutes)
ticket   INC0012345
reason   INC0012345: reset a stuck IAM sync
credentials written to /tmp/jit.credentials (profile jit)
```

Every request is refused without a reason, a ticket, MFA, or a duration inside
15 to 60 minutes. The session record written to `logs/jit-sessions.jsonl` holds
no credentials.

Audit who has elevated access right now:

```bash
python3 scripts/audit_sessions.py --role JIT-Privileged-Access --hours 24
```

```
started              mins mfa  active ticket       session           justification
---------------------------------------------------------------------------------------
2026-12-25T03:00:00    60 yes  yes    INC0012345   rohit-incident    INC0012345 reset stuck IAM sync
2026-12-25T02:30:00   720 NO   yes                 contractor
2026-12-24T22:00:00    15 yes  no     CHG0099      priya-migration   CHG0099 schema migration

3 session(s) in the window, 2 still active
WARNING: 1 session(s) were assumed without MFA
WARNING: 1 session(s) carry no justification tag
```

That output is from the test fixture, which deliberately includes a bad session:
a twelve hour session with no MFA and no reason. The report catches all three
things without being told what to look for.

Check the role has not drifted:

```bash
python3 scripts/check_guardrails.py --role JIT-Privileged-Access
```

```
JIT-Privileged-Access: guardrails hold (<= 3600s, MFA, justification and ticket required)
```

Run that in CI. It fails with a list of what changed if someone raises the
session ceiling, drops the MFA condition, or lets any principal assume the role.

Deploy the role from scratch: `ACCOUNT_ID=111122223333 ./scripts/setup.sh`.

## Demo

Pasted from a real run on 25 December 2026. The CloudTrail and guardrail demos
read the fixtures in `tests/fixtures/`, so they need no AWS account; the request
script's granted path does, and is the one thing here not captured.

### Who has elevated access right now

```bash
python3 scripts/audit_sessions.py --from-file tests/fixtures/cloudtrail.json --role JIT-Privileged-Access
```

```
started              mins mfa  active ticket       session                justification
---------------------------------------------------------------------------------------
2026-12-25T03:00:00    60 yes  yes    INC0012345   rohit-incident         INC0012345 reset stuck IAM sync
2026-12-25T02:30:00   720 NO   yes                 contractor             
2026-12-24T22:00:00    15 yes  no     CHG0099      priya-migration        CHG0099 schema migration

3 session(s) in the window, 2 still active
WARNING: 1 session(s) were assumed without MFA
WARNING: 1 session(s) carry no justification tag
report: /tmp/demo/jit-audit.json
```

The fixture deliberately includes a twelve hour session with no MFA and no
justification. The report flags all three without being told what to look for.

### The guardrail check

```bash
python3 scripts/check_guardrails.py --from-file tests/fixtures/role-ok.json
```

```
JIT-Privileged-Access: guardrails hold (<= 3600s, MFA, justification and ticket required)
```

```bash
python3 scripts/check_guardrails.py --from-file tests/fixtures/role-bad.json
```

```
guardrails failed:
  - JIT-Privileged-Access: MaxSessionDuration is 43200s, above the 3600s ceiling
  - JIT-Privileged-Access: trust policy allows any principal to assume the role
  - JIT-Privileged-Access: trust policy does not require MFA
  - JIT-Privileged-Access: trust policy does not require a justification session tag
  - JIT-Privileged-Access: trust policy does not require a ticket session tag
```

That second run exits 1, which is what makes it usable in CI: drift is a failed
build, not a finding someone reads next quarter.

### A request that gets refused

```bash
python3 scripts/request_access.py --role arn:aws:iam::111122223333:role/JIT-Privileged-Access --reason "" --ticket INC0012345
```

```
error: --reason is required: the session tag is the audit trail
```

Same for a missing ticket, a duration over an hour, or an MFA code without its
serial. A request that passes prints the role ARN, the expiry, the ticket and
the reason, and appends one line to `logs/jit-sessions.jsonl` with no
credentials in it.

### The tests

```bash
python3 -m unittest discover -s tests -t . -v
```

```
test_cli_exits_non_zero_on_a_bad_snapshot (tests.test_jit.GuardrailTest) ... ok
test_compliant_role_passes (tests.test_jit.GuardrailTest) ... ok
test_permissive_role_reports_every_problem (tests.test_jit.GuardrailTest) ... ok
test_a_user_arn_is_not_a_role (tests.test_jit.RequestAccessTest) ... ok
test_duration_above_one_hour_is_refused (tests.test_jit.RequestAccessTest) ... ok
test_duration_below_fifteen_minutes_is_refused (tests.test_jit.RequestAccessTest) ... ok
test_main_calls_sts_with_the_shaped_request (tests.test_jit.RequestAccessTest) ... ok
test_mfa_is_passed_through_when_given (tests.test_jit.RequestAccessTest) ... ok
test_reason_and_ticket_are_required (tests.test_jit.RequestAccessTest) ... ok
test_request_carries_reason_and_ticket_tags (tests.test_jit.RequestAccessTest) ... ok
test_session_record_never_holds_credentials (tests.test_jit.RequestAccessTest) ... ok
test_expiry_is_start_plus_duration (tests.test_jit.SessionAuditTest) ... ok
test_live_and_expired_sessions_are_separated (tests.test_jit.SessionAuditTest) ... ok
test_mfa_and_tags_are_read_from_the_event (tests.test_jit.SessionAuditTest) ... ok
test_newer_sessions_come_first (tests.test_jit.SessionAuditTest) ... ok
test_only_the_jit_role_is_reported (tests.test_jit.SessionAuditTest) ... ok

----------------------------------------------------------------------
Ran 16 tests in 0.218s

OK
guardrails failed:
  - JIT-Privileged-Access: MaxSessionDuration is 43200s, above the 3600s ceiling
  - JIT-Privileged-Access: trust policy allows any principal to assume the role
  - JIT-Privileged-Access: trust policy does not require MFA
  - JIT-Privileged-Access: trust policy does not require a justification session tag
  - JIT-Privileged-Access: trust policy does not require a ticket session tag
JIT-Privileged-Access: guardrails hold (<= 3600s, MFA, justification and ticket required)
granted  arn:aws:sts::1:assumed-role/JIT/x
expires  2026-12-25T05:00:00+00:00  (15 minutes)
ticket   T1
reason   why
```

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

Sixteen tests, no AWS account: request shaping and every rejection path, the
session record never carrying credentials, a stubbed `sts.assume_role` call
proving the exact parameters sent, guardrail evaluation against a compliant and a
permissive role snapshot, the CLI exit codes, and the CloudTrail parser
(expiry arithmetic, MFA detection, tag extraction, live versus expired sessions).

## Limitations, stated plainly

- `setup.sh` attaches `AdministratorAccess` to the JIT role as a placeholder.
  Replace it with the specific permissions your team needs; a JIT role that
  grants everything is better than standing access, not good.
- Approval is a ticket number, not a workflow. Wiring a Slack or ServiceNow
  approval in front of `request_access.py` is the next step.
- `audit_sessions.py` uses CloudTrail `lookup_events`, which is fine for a day
  or two. For a quarter, query CloudTrail Lake or export to S3 and Athena.
- The guardrail check reads one role. A real deployment runs it over every
  privileged role in the account.
- No permission boundaries or SCPs here. Those belong at the organisation level,
  and they are what stops someone recreating the problem with a new role.

## What this demonstrates

Time-bound privilege instead of standing privilege, policy-as-code with the
conditions that matter (MFA, session duration, session tags), a baseline deny so
the safe path is the only path, an audit that answers "who has admin right now
and why", and a guardrail check that treats IAM drift as a build failure.
