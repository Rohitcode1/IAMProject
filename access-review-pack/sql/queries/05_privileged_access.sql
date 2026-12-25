-- Every privileged entitlement and who holds it, with how long it has been
-- held and whether it has ever been used. The standing-privilege inventory.
-- Params: :as_of
SELECT
    a.app_name                                    AS application,
    a.criticality,
    e.entitlement_name,
    COUNT(g.grant_id)                             AS holders,
    SUM(CASE WHEN g.last_used_at IS NULL
              OR julianday(:as_of) - julianday(g.last_used_at) >= 90
             THEN 1 ELSE 0 END)                   AS holders_unused_90d
FROM entitlements e
JOIN applications a ON a.app_id = e.app_id
LEFT JOIN grants g  ON g.entitlement_id = e.entitlement_id AND g.status = 'active'
WHERE e.sensitivity = 'privileged'
GROUP BY a.app_name, a.criticality, e.entitlement_name
ORDER BY holders_unused_90d DESC, holders DESC, a.app_name;
