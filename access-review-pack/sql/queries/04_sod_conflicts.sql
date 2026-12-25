-- Separation-of-duties conflicts: one person holding both halves of a rule.
-- Params: :as_of
SELECT
    r.rule_id,
    r.rule_name,
    r.risk,
    u.user_id,
    u.display_name                                AS user_name,
    u.department,
    COALESCE(m.display_name, '(no manager on record)') AS manager,
    a1.app_name || ' / ' || e1.entitlement_name   AS entitlement_a,
    a2.app_name || ' / ' || e2.entitlement_name   AS entitlement_b,
    g1.granted_at                                 AS a_granted_at,
    g2.granted_at                                 AS b_granted_at,
    COALESCE(g1.last_used_at, 'never')            AS a_last_used,
    COALESCE(g2.last_used_at, 'never')            AS b_last_used
FROM sod_rules r
JOIN grants g1       ON g1.entitlement_id = r.entitlement_a AND g1.status = 'active'
JOIN grants g2       ON g2.entitlement_id = r.entitlement_b AND g2.status = 'active'
                    AND g2.user_id = g1.user_id
JOIN users u         ON u.user_id = g1.user_id AND u.status = 'active'
JOIN entitlements e1 ON e1.entitlement_id = r.entitlement_a
JOIN entitlements e2 ON e2.entitlement_id = r.entitlement_b
JOIN applications a1 ON a1.app_id = e1.app_id
JOIN applications a2 ON a2.app_id = e2.app_id
LEFT JOIN users m    ON m.user_id = u.manager_id
ORDER BY r.rule_id, u.display_name;
