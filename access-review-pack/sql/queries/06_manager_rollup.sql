-- One row per manager: how much access their team holds, how much is dormant,
-- how much is privileged. This is the sheet a manager signs.
-- Params: :as_of, :dormant_days
SELECT
    COALESCE(m.display_name, '(no manager on record)') AS manager,
    m.department,
    COUNT(DISTINCT u.user_id)                     AS team_size,
    COUNT(g.grant_id)                             AS active_grants,
    SUM(CASE WHEN e.sensitivity = 'privileged' THEN 1 ELSE 0 END) AS privileged_grants,
    SUM(CASE WHEN g.last_used_at IS NULL
              OR julianday(:as_of) - julianday(g.last_used_at) >= :dormant_days
             THEN 1 ELSE 0 END)                   AS dormant_grants
FROM users u
LEFT JOIN users m   ON m.user_id = u.manager_id
LEFT JOIN grants g  ON g.user_id = u.user_id AND g.status = 'active'
LEFT JOIN entitlements e ON e.entitlement_id = g.entitlement_id
WHERE u.status = 'active'
GROUP BY COALESCE(m.display_name, '(no manager on record)'), m.department
ORDER BY dormant_grants DESC, active_grants DESC;
