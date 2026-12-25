#!/usr/bin/env bash
# Create the JIT role and attach its policies. Edit the account id first.
#
#   ACCOUNT_ID=111122223333 ENGINEER_ROLE=IAM-Engineer ./scripts/setup.sh
set -euo pipefail

ACCOUNT_ID="${ACCOUNT_ID:?set ACCOUNT_ID to your 12-digit account id}"
ENGINEER_ROLE="${ENGINEER_ROLE:-IAM-Engineer}"
ROLE_NAME="JIT-Privileged-Access"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Replace the placeholder account in the policy documents before using them.
for file in "${HERE}"/iam/*.json; do
    sed "s/111122223333/${ACCOUNT_ID}/g" "${file}" > "/tmp/$(basename "${file}")"
done

echo "1/4 create the role with a one hour session ceiling"
aws iam create-role \
    --role-name "${ROLE_NAME}" \
    --assume-role-policy-document "file:///tmp/trust-policy-elevated-role.json" \
    --max-session-duration 3600 \
    --tags Key=team,Value=iam Key=purpose,Value=just-in-time-access

echo "2/4 attach the privileged permissions the role grants"
# Replace with the policy that actually represents the elevated access you need.
aws iam attach-role-policy \
    --role-name "${ROLE_NAME}" \
    --policy-arn "arn:aws:iam::aws:policy/AdministratorAccess"

echo "3/4 let engineers request it, with MFA and a justification tag"
aws iam put-role-policy \
    --role-name "${ENGINEER_ROLE}" \
    --policy-name "JIT-Request-Access" \
    --policy-document "file:///tmp/policy-jit-request.json"

echo "4/4 deny the same actions to the everyday role"
aws iam put-role-policy \
    --role-name "${ENGINEER_ROLE}" \
    --policy-name "Baseline-Deny-Privileged" \
    --policy-document "file:///tmp/policy-baseline-deny.json"

echo
echo "check the guardrails:"
echo "  python3 scripts/check_guardrails.py --role ${ROLE_NAME}"
