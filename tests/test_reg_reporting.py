"""
tests/test_reg_reporting.py
Control Test 5: Regulatory Reporting Completeness

Two sub-checks on regulatory report submissions:
  5a. Reports submitted after the regulatory deadline (late submissions)
  5b. Trades above threshold not captured in any submitted report (coverage gaps)
"""

import sqlite3
import pandas as pd
import json
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from audit.finding import Finding

# ── SQL ───────────────────────────────────────────────────────────────────────

POPULATION_SQL = "SELECT COUNT(*) FROM trades;"

LATE_SUBMISSION_SQL = """
-- 5a: Regulatory reports submitted after their deadline
SELECT
    report_id,
    report_type,
    submission_timestamp,
    regulatory_deadline,
    status,
    CAST(
        (julianday(submission_timestamp) - julianday(regulatory_deadline))
    AS INTEGER) AS days_late,
    '5a: Late submission' AS sub_check
FROM regulatory_reports
WHERE submission_timestamp > regulatory_deadline
ORDER BY days_late DESC;
"""

# Coverage gap: we identify all trade_ids referenced in submitted reports,
# then find trades in the trades table not covered by any report.
# We use a Python-side join since trade_references is stored as JSON.
SUBMITTED_REPORTS_SQL = """
SELECT report_id, trade_references, status
FROM regulatory_reports
WHERE status IN ('SUBMITTED', 'LATE');
"""

ALL_TRADES_SQL = "SELECT trade_id FROM trades;"

COMBINED_SQL = "\n\n".join([
    f"-- Population\n{POPULATION_SQL.strip()}",
    LATE_SUBMISSION_SQL.strip(),
    "-- 5b: Coverage gap (Python-side JSON join — see test_reg_reporting.py)",
    SUBMITTED_REPORTS_SQL.strip(),
    ALL_TRADES_SQL.strip(),
])


def _find_coverage_gaps(conn) -> pd.DataFrame:
    """
    Identify trades not captured in any submitted regulatory report.
    trade_references is stored as a JSON array — we expand it in Python.
    """
    reports_df = pd.read_sql_query(SUBMITTED_REPORTS_SQL, conn)
    all_trades_df = pd.read_sql_query(ALL_TRADES_SQL, conn)

    reported_trade_ids = set()
    for _, row in reports_df.iterrows():
        try:
            ids = json.loads(row["trade_references"])
            reported_trade_ids.update(ids)
        except (json.JSONDecodeError, TypeError):
            pass

    all_trade_ids = set(all_trades_df["trade_id"].tolist())
    unreported = all_trade_ids - reported_trade_ids

    if not unreported:
        return pd.DataFrame()

    unreported_df = pd.read_sql_query(
        f"""
        SELECT
            trade_id,
            trader_id,
            instrument,
            quantity,
            price,
            trade_date,
            settlement_date,
            status,
            counterparty,
            '5b: Trade missing from regulatory report' AS sub_check
        FROM trades
        WHERE trade_id IN ({','.join(['?' for _ in unreported])})
        ORDER BY trade_date
        """,
        conn,
        params=list(unreported),
    )
    return unreported_df


def run(db_path: str) -> Finding:
    conn = sqlite3.connect(db_path)

    try:
        population = conn.execute(POPULATION_SQL).fetchone()[0]

        late_df = pd.read_sql_query(LATE_SUBMISSION_SQL, conn)
        gap_df = _find_coverage_gaps(conn)

        dfs = [df for df in [late_df, gap_df] if not df.empty]
        exceptions_df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
        exception_count = len(exceptions_df)

        late_count = len(late_df)
        gap_count = len(gap_df)

        sub_counts = {
            "5a: Late submission": late_count,
            "5b: Trade missing from regulatory report": gap_count,
        }
        sub_checks = [f"{k} ({v} exceptions)" for k, v in sub_counts.items()]

        risk = "HIGH" if late_count > 0 else "MEDIUM"

        return Finding(
            control_id="CTL-005",
            control_name="Regulatory Reporting Completeness",
            control_domain="Regulatory Compliance",
            control_objective=(
                "All reportable trades must be included in regulatory submissions filed "
                "on or before the applicable regulatory deadline. No trade above the "
                "reporting threshold should be omitted from submitted reports."
            ),
            condition=(
                f"{exception_count} regulatory reporting exceptions identified: "
                f"{late_count} reports submitted after regulatory deadline, "
                f"{gap_count} trades not captured in any submitted report."
            ),
            criteria=(
                "Per MiFID II Article 26 and EMIR Reporting Obligation: trade reports must "
                "be submitted by T+1. All trades above the applicable threshold must be "
                "included. Late or incomplete submissions may trigger FCA supervisory action."
            ),
            cause=(
                "Regulatory reporting pipeline does not perform pre-submission completeness "
                "checks against the trade blotter. Deadline monitoring is a manual process "
                "with no automated escalation on approaching deadlines."
            ),
            effect=(
                "Late or incomplete regulatory reporting exposes the firm to FCA enforcement "
                "action, financial penalties, and reputational risk. Missing trades in "
                "regulatory submissions may be interpreted as wilful non-disclosure."
            ),
            recommendation=(
                "Implement automated pre-submission reconciliation between the trade blotter "
                "and regulatory report coverage. Deploy deadline alerting 48 hours before "
                "submission cut-off with automated escalation to the Compliance team. "
                "Introduce a completeness attestation step requiring sign-off before submission."
            ),
            population=population,
            sample=population,
            exceptions_found=exception_count,
            risk_rating=risk,
            exception_records=exceptions_df,
            sql_query=COMBINED_SQL,
            sub_checks=sub_checks,
        )

    except Exception as e:
        return Finding(
            control_id="CTL-005",
            control_name="Regulatory Reporting Completeness",
            control_domain="Regulatory Compliance",
            control_objective="Completeness and timeliness of MiFID II / EMIR trade reporting.",
            condition="Test execution failed.",
            criteria="", cause="", effect="", recommendation="",
            population=0, sample=0, exceptions_found=0,
            risk_rating="ERROR",
            sql_query=COMBINED_SQL,
            error_message=str(e),
        )
    finally:
        conn.close()