# Pushing the three projects to GitHub

Everything in this zip is finished: the code runs, the tests pass, and each
folder is its own git repository waiting for a first commit. Nothing has been
pushed anywhere.

Do them one at a time. Ten minutes total.

---

## Before you start

- GitHub CLI (`gh`) is optional. If you have it, `gh auth login` once and the
  commands marked "with gh" work as written. Without it, create each repository
  in the browser at https://github.com/new (public, **no** README, **no**
  .gitignore, **no** licence, because those files already exist here).
- Use the same repository names as the folders: `okta-jml-automation`,
  `access-review-pack`, `aws-jit-privileged-access`.
- The folders are in this zip next to this file. Unzip it somewhere sensible,
  for example `~/iam-projects`.

---

## 1. okta-jml-automation

```bash
cd ~/iam-projects/okta-jml-automation

git init -b main
git add .
git commit -m "Okta joiner-mover-leaver automation with dry run and audit trail"

# with gh (creates the repo and pushes in one step):
gh repo create Rohitcode1/okta-jml-automation --public --source=. --push

# without gh, after creating the empty repo on github.com:
git remote add origin https://github.com/Rohitcode1/okta-jml-automation.git
git push -u origin main
```

Check it runs from a clean clone:

```bash
python3 -m unittest discover -s tests -t . -v
python3 -m okta_jml.cli --csv data/sample_lifecycle.csv --dry-run
```

Repository description to paste on GitHub:
`Joiner, mover and leaver automation for Okta: CSV in, audited lifecycle changes out, dry-run by default.`

Topics: `okta` `iam` `identity` `python` `access-management` `automation` `audit`

---

## 2. access-review-pack

```bash
cd ~/iam-projects/access-review-pack

git init -b main
git add .
git commit -m "Access review pack: SQL, workbook and Power BI model for quarterly UAR"

gh repo create Rohitcode1/access-review-pack --public --source=. --push
# or: git remote add origin https://github.com/Rohitcode1/access-review-pack.git && git push -u origin main
```

The generated workbook is committed under `examples/`, so the repo shows the
result without anyone running it. Regenerate it any time:

```bash
python3 -m pip install -r requirements.txt
python3 scripts/generate_review_pack.py --data data --out outputs --as-of 2026-12-25
python3 -m unittest discover -s tests -t . -v
```

Description:
`Quarterly user access review from an entitlement export: orphaned access, dormancy, SoD conflicts, manager rollups, in SQL and Excel.`

Topics: `access-review` `iam` `sql` `powerbi` `python` `compliance` `sod`

---

## 3. aws-jit-privileged-access

```bash
cd ~/iam-projects/aws-jit-privileged-access

git init -b main
git add .
git commit -m "Just-in-time privileged access on AWS: MFA-gated role, session tags, guardrails, CloudTrail audit"

gh repo create Rohitcode1/aws-jit-privileged-access --public --source=. --push
# or: git remote add origin https://github.com/Rohitcode1/aws-jit-privileged-access.git && git push -u origin main
```

Nothing here needs an AWS account to run the tests:

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -t . -v
python3 scripts/audit_sessions.py --from-file tests/fixtures/cloudtrail.json --role JIT-Privileged-Access
python3 scripts/check_guardrails.py --from-file tests/fixtures/role-ok.json
```

Description:
`Time-bound privileged access on AWS: MFA and justification required to assume the role, one hour ceiling, CloudTrail session audit, drift checks.`

Topics: `aws` `iam` `least-privilege` `pam` `cloudtrail` `security` `python`

---

## 4. The profile README

`profile-readme/README.md` is the page that shows on your GitHub profile. To make
it live:

1. Create a **public** repository named exactly `Rohitcode1` (your username).
2. Copy `profile-readme/README.md` into it as `README.md`.
3. Commit and push.

```bash
cd ~/iam-projects/profile-readme
git init -b main
git add README.md
git commit -m "Profile README"
gh repo create Rohitcode1/Rohitcode1 --public --source=. --push
```

---

## 5. Then, in the browser (five minutes, worth it)

1. **Profile:** set your name to `Rohit Kumar`, a bio such as
   `IAM engineer, Bengaluru. Okta, SSO and MFA, privileged access, access reviews.`,
   location `Bengaluru, India`, and the website to your portfolio link
   `https://files.instinct.com/ghaxulj15v9e-rohit-kumar-iam-engineer-on-okta`.
2. **Pin** the three new repositories: profile page, "Customize your pins".
3. **Deal with the two old repositories.** `exam` and `CODSOFT` are both empty
   (no commits), and an empty repository on a profile looks worse than no
   repository. Either delete them (Settings, bottom, Delete this repository) or
   leave them unpinned and out of sight.
4. Check each new repo shows the description and topics you set, and that the
   README renders (GitHub shows it automatically).

---

## A note on what is not here

- No credentials, no tokens, no `.env` files. `.gitignore` in each project
  excludes logs and virtualenvs.
- The Okta tool talks to a tenant you own; the AWS one talks to an account you
  own. Both are safe to run in dry-run or fixture mode, which is what the tests
  do.
- These are labs. The READMEs say so, in the limitations section, which is the
  honest thing to show a reviewer.
