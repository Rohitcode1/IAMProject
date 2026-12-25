-- The user access review worklist: one row per active grant, ready to send to
-- the reviewer. The last two columns are left empty on purpose; the reviewer
-- fills them (or your workflow does).
-- Params: :as_of (date)
-- PostgreSQL: replace julianday(:as_of) - julianday(...) with (:as_of::date - date_col)
SELECT
    u.user_id,
    u.display_name                                AS user_name,
    u.email,
    u.department,
    u.title,
    COALESCE(m.display_name, '(no manager on record)') AS manager,
    a.app_name                                    AS application,
    a.criticality,
    e.entitlement_name,
    e.sensitivity,
    g.granted_at,
    g.granted_by,
    COALESCE(g.last_used_at, 'never')             AS last_used,
    CASE
        WHEN g.last_used_at IS NULL THEN NULL
        ELSE CAST(julianday(:as_of) - julianday(g.last_used_at) AS INTEGER)
    END                                           AS days_since_last_use,
    CAST(julianday(:as_of) - julianday(g.granted_at) AS INTEGER) AS age_days,
    ''                                            AS reviewer_decision,
    ''                                            AS reviewer_note
FROM grants g
JOIN users u        ON u.user_id = g.user_id
JOIN entitlements e ON e.entitlement_id = g.entitlement_id
JOIN applications a ON a.app_id = e.app_id
LEFT JOIN users m   ON m.user_id = u.manager_id
WHERE g.status = 'active'
  AND u.status = 'active'
ORDER BY a.criticality DESC, u.department, u.display_name, a.app_name;
