"""
tests/test_sod.py
Control Test 1: Segregation of Duties

Finds users who hold both TRADE_ENTRY and TRADE_APPROVAL permissions simultaneously.
In a properly controlled system these permission sets must be mutually exclusive.
"""

import sqlite3
import pandas as pd
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from audit.finding import Finding

# ── SQL ───────────────────────────────────────────────────────────────────────

POPULATION_SQL = """
SELECT COUNT(*) AS total
FROM users
WHERE (
    permissions LIKE '%TRADE_ENTRY%'
    OR permissions LIKE '%TRADE_APPROVAL%'
)
AND account_status = 'ACTIVE'
AND is_service_account = 0;
"""

EXCEPTION_SQL = """
SELECT
    user_id,
    full_name,
    role,
    department,
    permissions,
    account_status,
    last_login
FROM users
WHERE
    permissions LIKE '%TRADE_ENTRY%'
    AND permissions LIKE '%TRADE_APPROVAL%'
    AND account_status = 'ACTIVE'
    AND is_service_account = 0
ORDER BY department, full_name;
"""

COMBINED_SQL = f"""-- Population query
{POPULATION_SQL.strip()}

-- Exception query (users with SoD conflict)
{EXCEPTION_SQL.strip()}"""


def run(db_path: str) -> Finding:
    """Execute the SoD control test and return a Finding."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    try:
        # Population count
        population = conn.execute(POPULATION_SQL).fetchone()[0]

        # Exception records
        exceptions_df = pd.read_sql_query(EXCEPTION_SQL, conn)
        exception_count = len(exceptions_df)

        return Finding(
            control_id="CTL-001",
            control_name="Segregation of Duties",
            control_domain="Access Control",
            control_objective=(
                "No single user should hold both TRADE_ENTRY and TRADE_APPROVAL "
                "permissions. These roles must be mutually exclusive to prevent "
                "end-to-end trade processing by a single individual."
            ),
            condition=(
                f"{exception_count} active users were identified holding both "
                "TRADE_ENTRY and TRADE_APPROVAL permissions simultaneously."
            ),
            criteria=(
                "Per Access Control Policy TRD-001, TRADE_ENTRY and TRADE_APPROVAL "
                "permissions are mutually exclusive. No user should hold both."
            ),
            cause=(
                "The access provisioning workflow does not enforce SoD conflict "
                "detection at the point of granting permissions. Role assignments "
                "are applied manually without automated conflict checks."
            ),
            effect=(
                "Individuals with both permissions can enter and self-approve trades "
                "without independent oversight, creating undetected fraud risk and "
                "breaching the firm's four-eyes principle for trade processing."
            ),
            recommendation=(
                "Implement automated SoD conflict detection in the access provisioning "
                "workflow to prevent conflicting permission combinations at point of grant. "
                "Revoke conflicting permissions for identified users pending role review "
                "with Asset Management business owners. Introduce quarterly SoD "
                "attestation reviews."
            ),
            population=population,
            sample=population,
            exceptions_found=exception_count,
            risk_rating="HIGH",
            exception_records=exceptions_df,
            sql_query=COMBINED_SQL,
            sub_checks=["SoD Conflict: TRADE_ENTRY ∩ TRADE_APPROVAL"],
        )

    except Exception as e:
        return Finding(
            control_id="CTL-001",
            control_name="Segregation of Duties",
            control_domain="Access Control",
            control_objective="Mutual exclusivity of trade entry and approval permissions.",
            condition="Test execution failed.",
            criteria="", cause="", effect="", recommendation="",
            population=0, sample=0, exceptions_found=0,
            risk_rating="ERROR",
            sql_query=COMBINED_SQL,
            error_message=str(e),
        )
    finally:
        conn.close()