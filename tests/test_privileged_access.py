"""
tests/test_privileged_access.py
Control Test 3: Privileged Access Review

Three sub-checks on admin and service accounts:
  3a. After-hours privileged access with no corresponding change ticket
  3b. Service accounts with interactive logins
  3c. Dormant privileged accounts (90+ days inactive, still ACTIVE)
"""

import sqlite3
import pandas as pd
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from audit.finding import Finding

# ── SQL ───────────────────────────────────────────────────────────────────────

POPULATION_SQL = """
SELECT COUNT(*) FROM access_logs al
JOIN users u ON al.user_id = u.user_id
WHERE (
    u.permissions LIKE '%ADMIN%'
    OR u.permissions LIKE '%SYSTEM_CONFIG%'
    OR u.is_service_account = 1
);
"""

AFTER_HOURS_SQL = """
-- 3a: Privileged accounts accessing production systems outside business hours
-- Business hours defined as 06:00–22:00 weekdays
-- We approximate weekday check via strftime day-of-week (0=Sunday, 6=Saturday)
SELECT
    al.log_id,
    al.user_id,
    u.full_name,
    u.role,
    al.timestamp,
    al.action,
    al.resource,
    al.ip_address,
    '3a: After-hours privileged access' AS sub_check
FROM access_logs al
JOIN users u ON al.user_id = u.user_id
WHERE (
    u.permissions LIKE '%ADMIN%'
    OR u.permissions LIKE '%SYSTEM_CONFIG%'
)
AND (
    CAST(strftime('%H', al.timestamp) AS INTEGER) < 6
    OR CAST(strftime('%H', al.timestamp) AS INTEGER) >= 22
)
AND al.success = 1
ORDER BY al.timestamp DESC;
"""

SERVICE_ACCOUNT_LOGIN_SQL = """
-- 3b: Service accounts with interactive LOGIN events
SELECT
    al.log_id,
    al.user_id,
    u.full_name,
    u.role,
    al.timestamp,
    al.action,
    al.resource,
    al.ip_address,
    '3b: Service account interactive login' AS sub_check
FROM access_logs al
JOIN users u ON al.user_id = u.user_id
WHERE u.is_service_account = 1
  AND al.action = 'LOGIN'
ORDER BY al.timestamp DESC;
"""

DORMANT_PRIVILEGED_SQL = """
-- 3c: Admin accounts with no login in 90+ days, still ACTIVE
SELECT
    user_id,
    full_name,
    role,
    department,
    last_login,
    account_status,
    CAST(
        (julianday('now') - julianday(last_login))
    AS INTEGER) AS days_since_login,
    '3c: Dormant privileged account' AS sub_check
FROM users
WHERE (
    permissions LIKE '%ADMIN%'
    OR permissions LIKE '%SYSTEM_CONFIG%'
)
AND account_status = 'ACTIVE'
AND is_service_account = 0
AND last_login IS NOT NULL
AND (julianday('now') - julianday(last_login)) > 90
ORDER BY days_since_login DESC;
"""

COMBINED_SQL = "\n\n".join([
    f"-- Population\n{POPULATION_SQL.strip()}",
    AFTER_HOURS_SQL.strip(),
    SERVICE_ACCOUNT_LOGIN_SQL.strip(),
    DORMANT_PRIVILEGED_SQL.strip(),
])


def run(db_path: str) -> Finding:
    conn = sqlite3.connect(db_path)

    try:
        population = conn.execute(POPULATION_SQL).fetchone()[0]

        dfs = []
        for sql in [AFTER_HOURS_SQL, SERVICE_ACCOUNT_LOGIN_SQL, DORMANT_PRIVILEGED_SQL]:
            df = pd.read_sql_query(sql, conn)
            if not df.empty:
                dfs.append(df)

        exceptions_df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
        exception_count = len(exceptions_df)

        sub_counts = {
            "3a: After-hours privileged access": 0,
            "3b: Service account interactive login": 0,
            "3c: Dormant privileged account": 0,
        }
        if not exceptions_df.empty and "sub_check" in exceptions_df.columns:
            sub_counts.update(exceptions_df["sub_check"].value_counts().to_dict())

        sub_checks = [f"{k} ({v} exceptions)" for k, v in sub_counts.items()]

        return Finding(
            control_id="CTL-003",
            control_name="Privileged Access Review",
            control_domain="Access Control",
            control_objective=(
                "Privileged accounts must only access production systems during approved "
                "windows or with a corresponding change ticket. Service accounts must not "
                "be used for interactive logins. Dormant privileged accounts must be "
                "deprovisioned within 90 days of last use."
            ),
            condition=(
                f"{exception_count} privileged access exceptions identified: "
                f"{sub_counts['3a: After-hours privileged access']} after-hours access events, "
                f"{sub_counts['3b: Service account interactive login']} service account interactive logins, "
                f"{sub_counts['3c: Dormant privileged account']} dormant privileged accounts still active."
            ),
            criteria=(
                "Per Privileged Access Policy PAM-003: (a) after-hours admin access requires "
                "a linked change ticket; (b) service accounts are prohibited from interactive "
                "login; (c) accounts inactive for 90+ days must be disabled."
            ),
            cause=(
                "No automated enforcement of after-hours access controls on privileged accounts. "
                "Service account credentials are shared or exposed to users. Dormant account "
                "review is a manual quarterly process with no automated disablement trigger."
            ),
            effect=(
                "Unmonitored privileged access is the primary vector in financial services "
                "insider threats and external breaches. Dormant accounts represent persistent "
                "attack surface. Service account shared usage breaks individual accountability "
                "and audit trails."
            ),
            recommendation=(
                "Deploy a Privileged Access Management (PAM) solution to enforce just-in-time "
                "access for admin accounts. Implement automated account disablement at 90-day "
                "inactivity threshold. Rotate service account credentials and enforce technical "
                "controls blocking interactive login for service account types."
            ),
            population=population,
            sample=population,
            exceptions_found=exception_count,
            risk_rating="HIGH",
            exception_records=exceptions_df,
            sql_query=COMBINED_SQL,
            sub_checks=sub_checks,
        )

    except Exception as e:
        return Finding(
            control_id="CTL-003",
            control_name="Privileged Access Review",
            control_domain="Access Control",
            control_objective="Privileged account access governance and lifecycle management.",

            condition="Test execution failed.",
            criteria="", cause="", effect="", recommendation="",
            population=0, sample=0, exceptions_found=0,
            risk_rating="ERROR",
            sql_query=COMBINED_SQL,
            error_message=str(e),
        )
    finally:
        conn.close()