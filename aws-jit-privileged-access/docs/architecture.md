# Design notes

## The problem

Standing privileged access has three failure modes, and all three are about time:

1. **It outlives the need.** Access granted for one incident stays for years.
2. **It cannot be explained.** By the time anyone asks why someone has admin,
   the ticket is closed and the requester has left.
3. **It is invisible between audits.** Nobody can list who holds elevated access
   at 2am on a Sunday, so nobody notices when it is wrong.

Time-bound access addresses the first. Session tags address the second.
CloudTrail plus a session report addresses the third.

## Components

| Component | Where | What it enforces |
| --- | --- | --- |
| JIT role trust policy | `iam/trust-policy-elevated-role.json` | only `IAM-Engineer` may assume it; MFA required; MFA fresher than an hour; caller must carry `team=iam`; justification and ticket session tags required |
| Session ceiling | role `MaxSessionDuration` | 3600 seconds, the hard limit STS will honour |
| Request policy | `iam/policy-jit-request.json` | the engineer role may assume the JIT role only with MFA and only for 3600 seconds or less, and may tag the session |
| Baseline deny | `iam/policy-baseline-deny.json` | privileged actions denied on the everyday role regardless of any other policy |
| Guardrail check | `scripts/check_guardrails.py` | fails if the role stops enforcing the above |
| Session audit | `scripts/audit_sessions.py` | who assumed the role, from where, why, for how long, and whether it is still live |

## Why a baseline deny as well as a trust policy

The trust policy controls who may enter the JIT role. It says nothing about the
role someone is already in. If the engineer role happens to carry
`iam:CreateAccessKey` from an old attachment, the JIT role is decoration. The
explicit deny makes the safe path the only path, and explicit denies beat every
allow in IAM, including future ones nobody has written yet.

## Control mapping

| Control | Where it lives |
| --- | --- |
| Least privilege | baseline deny; JIT role scoped to what the team actually needs |
| Time-bound access | `MaxSessionDuration` 3600, plus a request-side ceiling |
| Strong authentication | `aws:MultiFactorAuthPresent` and `aws:MultiFactorAuthAge` conditions |
| Accountability | `justification` and `ticket` session tags, carried into CloudTrail |
| Auditability | AssumeRole events plus `audit_sessions.py` |
| Change control | `check_guardrails.py` in CI, policies in git |
| Monitoring | active-session report; the MFA and justification warnings are the alerting hook |

## Failure modes this still has

- **Someone with `iam:*` can undo it.** The guardrail check catches drift after
  the fact; only an SCP or a permission boundary stops it happening.
- **A ticket number is not an approval.** It is a link to one. The approval
  itself still lives in the ticketing system.
- **CloudTrail `lookup_events` is rate limited.** Fine for a day, not for a
  quarter. Lake or Athena for the long view.
- **The role's permissions are the real blast radius.** One hour of
  `AdministratorAccess` is still one hour of everything.

## Extending it

- Put an approval in front: the request script posts to Slack, the session is
  only created after a second person clicks approve.
- Use IAM Identity Center permission sets instead of a standalone role, so the
  same pattern applies to every account in the organisation.
- Add a session policy that narrows the role further per request, so the reason
  on the ticket decides what the session can touch.
- Alert when `audit_sessions.py` sees a session without MFA, or a duration above
  the ceiling.
