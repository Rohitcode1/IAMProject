-- Access nobody has used in :dormant_days days, or never. Sensitive and
-- privileged entitlements first, because that is where the risk sits.
-- Params: :as_of, :dormant_days
SELECT
    u.user_id,
    u.display_name                                AS user_name,
    u.department,
    COALESCE(m.display_name, '(no manager on record)') AS manager,
    a.app_name                                    AS application,
    a.criticality,
    e.entitlement_name,
    e.sensitivity,
    g.granted_at,
    COALESCE(g.last_used_at, 'never')             AS last_used,
    CASE
        WHEN g.last_used_at IS NULL THEN NULL
        ELSE CAST(julianday(:as_of) - julianday(g.last_used_at) AS INTEGER)
    END                                           AS days_since_last_use
FROM grants g
JOIN users u        ON u.user_id = g.user_id
JOIN entitlements e ON e.entitlement_id = g.entitlement_id
JOIN applications a ON a.app_id = e.app_id
LEFT JOIN users m   ON m.user_id = u.manager_id
WHERE g.status = 'active'
  AND u.status = 'active'
  AND (g.last_used_at IS NULL
       OR julianday(:as_of) - julianday(g.last_used_at) >= :dormant_days)
ORDER BY
    CASE e.sensitivity WHEN 'privileged' THEN 0 WHEN 'sensitive' THEN 1 ELSE 2 END,
    days_since_last_use DESC,
    u.display_name;
