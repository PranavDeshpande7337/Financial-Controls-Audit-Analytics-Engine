"""
tests/test_change_mgmt.py
Control Test 4: Change Management Compliance

Three sub-checks on the change log:
  4a. Changes executed outside approved maintenance windows
  4b. Emergency changes without post-implementation review
  4c. Changes with no ticket reference
"""

import sqlite3
import pandas as pd
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from audit.finding import Finding

# ── SQL ───────────────────────────────────────────────────────────────────────

POPULATION_SQL = "SELECT COUNT(*) FROM change_log;"

OUTSIDE_WINDOW_SQL = """
-- 4a: Changes executed outside their approved maintenance window
SELECT
    change_id,
    requestor_id,
    approver_id,
    change_type,
    system_affected,
    planned_window_start,
    planned_window_end,
    actual_execution_time,
    ticket_reference,
    is_emergency,
    '4a: Executed outside approved window' AS sub_check
FROM change_log
WHERE
    planned_window_start IS NOT NULL
    AND planned_window_end IS NOT NULL
    AND is_emergency = 0
    AND (
        actual_execution_time < planned_window_start
        OR actual_execution_time > planned_window_end
    )
ORDER BY actual_execution_time DESC;
"""

EMERGENCY_NO_REVIEW_SQL = """
-- 4b: Emergency changes without post-implementation review
SELECT
    change_id,
    requestor_id,
    approver_id,
    change_type,
    system_affected,
    planned_window_start,
    planned_window_end,
    actual_execution_time,
    ticket_reference,
    is_emergency,
    '4b: Emergency change — no post-impl review' AS sub_check
FROM change_log
WHERE
    is_emergency = 1
    AND post_impl_review_done = 0
ORDER BY actual_execution_time DESC;
"""

NO_TICKET_SQL = """
-- 4c: Changes with no ticket reference
SELECT
    change_id,
    requestor_id,
    approver_id,
    change_type,
    system_affected,
    planned_window_start,
    planned_window_end,
    actual_execution_time,
    ticket_reference,
    is_emergency,
    '4c: No ticket reference' AS sub_check
FROM change_log
WHERE
    ticket_reference IS NULL
    OR TRIM(ticket_reference) = ''
ORDER BY actual_execution_time DESC;
"""

COMBINED_SQL = "\n\n".join([
    f"-- Population\n{POPULATION_SQL.strip()}",
    OUTSIDE_WINDOW_SQL.strip(),
    EMERGENCY_NO_REVIEW_SQL.strip(),
    NO_TICKET_SQL.strip(),
])


def run(db_path: str) -> Finding:
    conn = sqlite3.connect(db_path)

    try:
        population = conn.execute(POPULATION_SQL).fetchone()[0]

        dfs = []
        for sql in [OUTSIDE_WINDOW_SQL, EMERGENCY_NO_REVIEW_SQL, NO_TICKET_SQL]:
            df = pd.read_sql_query(sql, conn)
            if not df.empty:
                dfs.append(df)

        exceptions_df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
        exception_count = len(exceptions_df)

        sub_counts = {
            "4a: Executed outside approved window": 0,
            "4b: Emergency change — no post-impl review": 0,
            "4c: No ticket reference": 0,
        }
        if not exceptions_df.empty and "sub_check" in exceptions_df.columns:
            sub_counts.update(exceptions_df["sub_check"].value_counts().to_dict())

        sub_checks = [f"{k} ({v} exceptions)" for k, v in sub_counts.items()]

        return Finding(
            control_id="CTL-004",
            control_name="Change Management Compliance",
            control_domain="IT General Controls",
            control_objective=(
                "All production system changes must be executed within approved maintenance "
                "windows, reference an authorised change ticket, and — in the case of "
                "emergency changes — have a completed post-implementation review."
            ),
            condition=(
                f"{exception_count} change management exceptions identified: "
                f"{sub_counts['4a: Executed outside approved window']} changes outside approved windows, "
                f"{sub_counts['4b: Emergency change — no post-impl review']} emergency changes without PIR, "
                f"{sub_counts['4c: No ticket reference']} changes with no ticket reference."
            ),
            criteria=(
                "Per Change Management Policy CHG-004: all production changes must execute within "
                "the approved window; emergency changes require post-implementation review within "
                "48 hours; every change must reference an authorised change ticket."
            ),
            cause=(
                "Change management tooling does not enforce pre-execution window validation. "
                "Emergency change process lacks automated PIR workflow creation. Ticket "
                "reference is a free-text field with no mandatory validation."
            ),
            effect=(
                "Uncontrolled changes to production systems are a primary source of operational "
                "incidents and a common vector for insider threats. Changes without audit trails "
                "breach regulatory obligations around system integrity and auditability."
            ),
            recommendation=(
                "Integrate change management tooling with deployment pipelines to block out-of-window "
                "deployments. Auto-create PIR tasks upon emergency change closure with mandatory "
                "completion within 48 hours. Enforce ticket reference as a non-null foreign key "
                "validated against the ITSM system at time of change logging."
            ),
            population=population,
            sample=population,
            exceptions_found=exception_count,
            risk_rating="MEDIUM",
            exception_records=exceptions_df,
            sql_query=COMBINED_SQL,
            sub_checks=sub_checks,
        )

    except Exception as e:
        return Finding(
            control_id="CTL-004",
            control_name="Change Management Compliance",
            control_domain="IT General Controls",
            control_objective="Production change governance, authorisation and traceability.",
            condition="Test execution failed.",
            criteria="", cause="", effect="", recommendation="",
            population=0, sample=0, exceptions_found=0,
            risk_rating="ERROR",
            sql_query=COMBINED_SQL,
            error_message=str(e),
        )
    finally:
        conn.close()