"""Generate a realistic, deterministic sample tenant.

The data is invented but shaped like a real one: 120 users across six
departments, 24 applications, per-application entitlements, and grants that
include the things a review is supposed to catch (leavers who kept access,
access nobody has used in months, users holding both halves of a
separation-of-duties pair).

    python3 scripts/make_sample_data.py --out data
"""
from __future__ import annotations

import argparse
import csv
import os
import random
from datetime import date, timedelta

SEED = 42
TODAY = date(2026, 12, 25)

DEPARTMENTS = ["Finance", "Engineering", "Sales", "Support", "Identity and Access Management", "People"]
TITLES = {
    "Finance": ["Financial Analyst", "Accounts Payable Clerk", "Controller"],
    "Engineering": ["Backend Engineer", "Data Engineer", "QA Engineer"],
    "Sales": ["Sales Manager", "Account Executive", "Sales Operations Analyst"],
    "Support": ["Support Agent", "Support Team Lead"],
    "Identity and Access Management": ["IAM Engineer", "IAM Analyst"],
    "People": ["Recruiter", "People Operations Partner"],
}
FIRST = ["Aarav", "Priya", "Neha", "Rahul", "Sunita", "Vikram", "Imran", "Ananya", "Rohit", "Meera",
         "Kabir", "Divya", "Arjun", "Sneha", "Farhan", "Ishita", "Karan", "Lakshmi", "Manoj", "Nisha",
         "Pooja", "Rakesh", "Sarita", "Tarun", "Uma", "Varun", "Yash", "Zara", "Aditi", "Bhavna"]
LAST = ["Nair", "Gupta", "Verma", "Rao", "Joshi", "Sheikh", "Iyer", "Menon", "Patel", "Reddy",
        "Sharma", "Singh", "Bose", "Chopra", "Desai", "Ghosh", "Kapoor", "Malhotra", "Pillai", "Sethi"]

APPS = [
    ("Salesforce", "Sales", "critical", [("Sales-User", "standard"), ("Sales-Admin", "privileged"), ("Report-Export", "sensitive")]),
    ("Workday", "People", "critical", [("Employee-Self-Service", "standard"), ("HR-Admin", "privileged"), ("Compensation-View", "sensitive")]),
    ("Okta Admin Console", "Identity and Access Management", "critical", [("Okta-ReadOnly-Admin", "sensitive"), ("Okta-Super-Admin", "privileged"), ("Okta-App-Admin", "privileged")]),
    ("AWS Production", "Engineering", "critical", [("AWS-ReadOnly", "standard"), ("AWS-PowerUser", "sensitive"), ("AWS-Administrator", "privileged")]),
    ("AWS Billing", "Finance", "high", [("Billing-View", "standard"), ("Billing-Admin", "privileged")]),
    ("Finance ERP", "Finance", "critical", [("AP-Clerk", "standard"), ("Payment-Release", "privileged"), ("Journal-Approver", "sensitive")]),
    ("Power BI Service", "Engineering", "medium", [("PowerBI-Viewer", "standard"), ("PowerBI-Workspace-Admin", "sensitive")]),
    ("GitHub Enterprise", "Engineering", "high", [("Repo-Read", "standard"), ("Repo-Write", "sensitive"), ("Org-Owner", "privileged")]),
    ("Jira", "Engineering", "medium", [("Jira-User", "standard"), ("Jira-Admin", "privileged")]),
    ("Zendesk", "Support", "high", [("Agent", "standard"), ("Admin", "privileged")]),
    ("Slack", "People", "medium", [("Member", "standard"), ("Workspace-Admin", "privileged")]),
    ("Confluence", "Engineering", "low", [("Reader", "standard"), ("Space-Admin", "sensitive")]),
    ("Coupa", "Finance", "high", [("Requisitioner", "standard"), ("Approver", "sensitive")]),
    ("DocuSign", "Sales", "medium", [("Sender", "standard"), ("Admin", "privileged")]),
    ("Snowflake", "Engineering", "high", [("Read-Only", "standard"), ("Write", "sensitive"), ("Account-Admin", "privileged")]),
    ("Tableau", "Finance", "medium", [("Viewer", "standard"), ("Site-Admin", "privileged")]),
    ("BambooHR", "People", "high", [("Self-Service", "standard"), ("HR-Admin", "privileged")]),
    ("ServiceNow", "Support", "high", [("Requester", "standard"), ("Change-Approver", "sensitive"), ("Admin", "privileged")]),
    ("CyberArk Vault", "Identity and Access Management", "critical", [("Safe-User", "sensitive"), ("Safe-Admin", "privileged")]),
    ("Splunk", "Support", "medium", [("Search-User", "standard"), ("Admin", "privileged")]),
    ("NetSuite", "Finance", "high", [("Viewer", "standard"), ("Admin", "privileged")]),
    ("Figma", "Engineering", "low", [("Editor", "standard"), ("Org-Admin", "privileged")]),
    ("Zoom", "People", "low", [("Member", "standard"), ("Admin", "privileged")]),
    ("Datadog", "Engineering", "high", [("Read", "standard"), ("Admin", "privileged")]),
]

SOD_RULES = [
    ("Finance ERP: AP-Clerk with Payment-Release", "Finance ERP", "AP-Clerk",
     "Finance ERP", "Payment-Release", "Create a payment and release it"),
    ("Finance ERP: Journal-Approver with Payment-Release", "Finance ERP", "Journal-Approver",
     "Finance ERP", "Payment-Release", "Approve and release money"),
    ("AWS: PowerUser with Billing-Admin", "AWS Production", "AWS-PowerUser",
     "AWS Billing", "Billing-Admin", "Change infrastructure and its billing"),
    ("ServiceNow: Change-Approver with Admin", "ServiceNow", "Change-Approver",
     "ServiceNow", "Admin", "Approve and deploy the change"),
    ("Okta: Super-Admin with HR-Admin", "Okta Admin Console", "Okta-Super-Admin",
     "Workday", "HR-Admin", "Change access and change employment records"),
]


def _iso(day: date) -> str:
    return day.isoformat()


def build(out_dir: str) -> None:
    rng = random.Random(SEED)
    os.makedirs(out_dir, exist_ok=True)

    users = []
    managers = {}
    for index, department in enumerate(DEPARTMENTS):
        for suffix in range(2):
            manager_id = f"U{index * 2 + suffix + 1:04d}"
            first = FIRST[(index * 2 + suffix) % len(FIRST)]
            last = LAST[(index + suffix) % len(LAST)]
            users.append({
                "user_id": manager_id,
                "email": f"{first.lower()}.{last.lower()}@example.com",
                "display_name": f"{first} {last}",
                "department": department,
                "title": TITLES[department][0],
                "manager_id": "",
                "status": "active",
                "start_date": _iso(TODAY - timedelta(days=900 + index * 30)),
                "termination_date": "",
            })
            managers.setdefault(department, []).append(manager_id)

    for number in range(13, 121):
        department = DEPARTMENTS[number % len(DEPARTMENTS)]
        first = FIRST[number % len(FIRST)]
        last = LAST[(number * 7) % len(LAST)]
        terminated = number % 19 == 0
        users.append({
            "user_id": f"U{number:04d}",
            "email": f"{first.lower()}.{last.lower()}{number}@example.com",
            "display_name": f"{first} {last}",
            "department": department,
            "title": rng.choice(TITLES[department]),
            "manager_id": rng.choice(managers[department]),
            "status": "terminated" if terminated else "active",
            "start_date": _iso(TODAY - timedelta(days=rng.randint(60, 1200))),
            "termination_date": _iso(TODAY - timedelta(days=rng.randint(5, 120))) if terminated else "",
        })

    applications, entitlements = [], []
    for index, (app_name, owner, criticality, ents) in enumerate(APPS, start=1):
        app_id = f"APP{index:03d}"
        applications.append({"app_id": app_id, "app_name": app_name, "owner": owner,
                             "criticality": criticality})
        for ent_index, (ent_name, sensitivity) in enumerate(ents, start=1):
            entitlements.append({
                "entitlement_id": f"{app_id}-E{ent_index}",
                "app_id": app_id,
                "entitlement_name": ent_name,
                "sensitivity": sensitivity,
            })

    by_app = {}
    for entitlement in entitlements:
        by_app.setdefault(entitlement["app_id"], []).append(entitlement)

    def find_entitlement(app_name: str, entitlement_name: str) -> dict:
        app_id = next(a["app_id"] for a in applications if a["app_name"] == app_name)
        return next(e for e in by_app[app_id] if e["entitlement_name"] == entitlement_name)

    grants = []
    counter = 1
    seen = set()
    active_users = [u for u in users if u["status"] == "active"]
    terminated_users = [u for u in users if u["status"] == "terminated"]

    def add_grant(user, entitlement, days_ago_granted, days_since_use):
        nonlocal counter
        # A real tenant does hold duplicate rows now and then; the sample keeps
        # one active grant per user and entitlement so the worklist stays clean.
        key = (user["user_id"], entitlement["entitlement_id"])
        if key in seen:
            return
        seen.add(key)
        granted = TODAY - timedelta(days=days_ago_granted)
        last_used = (TODAY - timedelta(days=days_since_use)) if days_since_use is not None else None
        grants.append({
            "grant_id": f"GR{counter:05d}",
            "user_id": user["user_id"],
            "entitlement_id": entitlement["entitlement_id"],
            "granted_at": _iso(granted),
            "granted_by": "access-request-workflow",
            "last_used_at": _iso(last_used) if last_used else "",
            "status": "active",
            "revoked_at": "",
        })
        counter += 1

    for user in active_users:
        for app in applications:
            if app["owner"] != user["department"]:
                continue
            for entitlement in by_app[app["app_id"]]:
                if entitlement["sensitivity"] == "standard" and rng.random() < 0.8:
                    add_grant(user, entitlement,
                              days_ago_granted=rng.randint(30, 800),
                              days_since_use=rng.randint(0, 30))

    for user in active_users:
        for _ in range(rng.randint(1, 3)):
            entitlement = rng.choice(entitlements)
            if entitlement["sensitivity"] == "standard":
                continue
            dormant = rng.random() < 0.22
            add_grant(user, entitlement,
                      days_ago_granted=rng.randint(90, 900),
                      days_since_use=(rng.randint(95, 500) if dormant
                                      else rng.randint(0, 60)))

    for user in terminated_users:
        for entitlement in rng.sample(entitlements, k=rng.randint(2, 5)):
            add_grant(user, entitlement,
                      days_ago_granted=rng.randint(200, 900),
                      days_since_use=rng.randint(30, 200))

    for _name, app_a, ent_a, app_b, ent_b, _risk in SOD_RULES:
        first_half = find_entitlement(app_a, ent_a)
        second_half = find_entitlement(app_b, ent_b)
        for user in rng.sample(active_users, k=3):
            add_grant(user, first_half, rng.randint(120, 600), rng.randint(0, 40))
            add_grant(user, second_half, rng.randint(120, 600), rng.randint(0, 40))

    sod_rules = []
    for rule_index, (rule_name, app_a, ent_a, app_b, ent_b, risk) in enumerate(SOD_RULES, start=1):
        sod_rules.append({
            "rule_id": f"SOD{rule_index:02d}",
            "rule_name": rule_name,
            "entitlement_a": find_entitlement(app_a, ent_a)["entitlement_id"],
            "entitlement_b": find_entitlement(app_b, ent_b)["entitlement_id"],
            "risk": risk,
        })

    def write(name, rows, fields):
        with open(os.path.join(out_dir, name), "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{name}: {len(rows)} rows")

    write("users.csv", users, list(users[0].keys()))
    write("applications.csv", applications, list(applications[0].keys()))
    write("entitlements.csv", entitlements, list(entitlements[0].keys()))
    write("grants.csv", grants, list(grants[0].keys()))
    write("sod_rules.csv", sod_rules, list(sod_rules[0].keys()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data")
    build(parser.parse_args().out)
