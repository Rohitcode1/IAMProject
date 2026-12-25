-- Access review pack schema.
-- Portable SQL: runs as-is on SQLite, and on PostgreSQL with TEXT -> VARCHAR
-- and the date arithmetic in the queries swapped (noted in each query file).

PRAGMA foreign_keys = ON;

CREATE TABLE users (
    user_id          TEXT PRIMARY KEY,
    email            TEXT NOT NULL UNIQUE,
    display_name     TEXT NOT NULL,
    department       TEXT NOT NULL,
    title            TEXT,
    manager_id       TEXT REFERENCES users(user_id),
    status           TEXT NOT NULL CHECK (status IN ('active', 'terminated')),
    start_date       TEXT,
    termination_date TEXT
);

CREATE TABLE applications (
    app_id      TEXT PRIMARY KEY,
    app_name    TEXT NOT NULL,
    owner       TEXT NOT NULL,
    criticality TEXT NOT NULL CHECK (criticality IN ('low', 'medium', 'high', 'critical'))
);

CREATE TABLE entitlements (
    entitlement_id   TEXT PRIMARY KEY,
    app_id           TEXT NOT NULL REFERENCES applications(app_id),
    entitlement_name TEXT NOT NULL,
    sensitivity      TEXT NOT NULL CHECK (sensitivity IN ('standard', 'sensitive', 'privileged'))
);

CREATE TABLE grants (
    grant_id       TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL REFERENCES users(user_id),
    entitlement_id TEXT NOT NULL REFERENCES entitlements(entitlement_id),
    granted_at     TEXT NOT NULL,
    granted_by     TEXT NOT NULL,
    last_used_at   TEXT,
    status         TEXT NOT NULL CHECK (status IN ('active', 'revoked')),
    revoked_at     TEXT
);

CREATE TABLE sod_rules (
    rule_id       TEXT PRIMARY KEY,
    rule_name     TEXT NOT NULL,
    entitlement_a TEXT NOT NULL REFERENCES entitlements(entitlement_id),
    entitlement_b TEXT NOT NULL REFERENCES entitlements(entitlement_id),
    risk          TEXT NOT NULL
);

CREATE INDEX idx_grants_user ON grants(user_id);
CREATE INDEX idx_grants_entitlement ON grants(entitlement_id);
CREATE INDEX idx_users_manager ON users(manager_id);
