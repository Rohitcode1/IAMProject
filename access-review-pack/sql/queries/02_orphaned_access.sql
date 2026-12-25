-- Leavers who still hold active access. This is the finding that fails audits.
-- Params: :as_of (date)
SELECT
    u.user_id,
    u.display_name                                AS user_name,
    u.email,
    u.status,
    u.termination_date,
    CAST(julianday(:as_of) - julianday(u.termination_date) AS INTEGER) AS days_since_termination,
    a.app_name                                    AS application,
    e.entitlement_name,
    e.sensitivity,
    g.grant_id,
    g.granted_at,
    COALESCE(g.last_used_at, 'never')             AS last_used
FROM grants g
JOIN users u        ON u.user_id = g.user_id
JOIN entitlements e ON e.entitlement_id = g.entitlement_id
JOIN applications a ON a.app_id = e.app_id
WHERE g.status = 'active'
  AND u.status = 'terminated'
ORDER BY days_since_termination DESC, e.sensitivity DESC, u.display_name;
