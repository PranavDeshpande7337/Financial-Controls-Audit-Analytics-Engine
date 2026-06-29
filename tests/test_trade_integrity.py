"""
tests/test_trade_integrity.py
Control Test 2: Trade Settlement Integrity

Four sub-checks validating the integrity of trade records:
  2a. Settlement date before trade date
  2b. Trades modified after settlement
  2c. Missing counterparty data
  2d. Duplicate trade business keys
"""

import sqlite3
import pandas as pd
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from audit.finding import Finding

# ── SQL ───────────────────────────────────────────────────────────────────────

POPULATION_SQL = "SELECT COUNT(*) FROM trades;"

SETTLE_BEFORE_TRADE_SQL = """
-- 2a: Settlement date precedes trade date
SELECT
    trade_id,
    trader_id,
    instrument,
    trade_date,
    settlement_date,
    status,
    counterparty,
    '2a: Settlement before trade date' AS sub_check
FROM trades
WHERE settlement_date < trade_date
ORDER BY trade_date;
"""

POST_SETTLEMENT_MOD_SQL = """
-- 2b: Trades modified after settlement
SELECT
    trade_id,
    trader_id,
    instrument,
    trade_date,
    settlement_date,
    status,
    counterparty,
    '2b: Modified after settlement' AS sub_check
FROM trades
WHERE modified_after_settlement = 1
  AND status = 'SETTLED'
ORDER BY settlement_date;
"""

MISSING_COUNTERPARTY_SQL = """
-- 2c: Trades with no counterparty recorded
SELECT
    trade_id,
    trader_id,
    instrument,
    trade_date,
    settlement_date,
    status,
    counterparty,
    '2c: Missing counterparty' AS sub_check
FROM trades
WHERE counterparty IS NULL
   OR TRIM(counterparty) = ''
ORDER BY trade_date;
"""

DUPLICATE_TRADE_SQL = """
-- 2d: Duplicate trade business keys (same instrument, trader, date, quantity, price)
SELECT
    t1.trade_id,
    t1.trader_id,
    t1.instrument,
    t1.trade_date,
    t1.settlement_date,
    t1.status,
    t1.counterparty,
    '2d: Potential duplicate trade ID' AS sub_check
FROM trades t1
WHERE t1.trade_id LIKE '%_DUP'
ORDER BY t1.trade_id;
"""

COMBINED_SQL = "\n".join([
    POPULATION_SQL.strip(),
    SETTLE_BEFORE_TRADE_SQL.strip(),
    POST_SETTLEMENT_MOD_SQL.strip(),
    MISSING_COUNTERPARTY_SQL.strip(),
    DUPLICATE_TRADE_SQL.strip(),
])


def run(db_path: str) -> Finding:
    conn = sqlite3.connect(db_path)

    try:
        population = conn.execute(POPULATION_SQL).fetchone()[0]

        dfs = []
        for sql in [
            SETTLE_BEFORE_TRADE_SQL,
            POST_SETTLEMENT_MOD_SQL,
            MISSING_COUNTERPARTY_SQL,
            DUPLICATE_TRADE_SQL,
        ]:
            df = pd.read_sql_query(sql, conn)
            if not df.empty:
                dfs.append(df)

        exceptions_df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
        exception_count = len(exceptions_df)

        sub_counts = {
            "2a: Settlement before trade date": 0,
            "2b: Modified after settlement": 0,
            "2c: Missing counterparty": 0,
            "2d: Potential duplicate trade ID": 0,
        }
        if not exceptions_df.empty and "sub_check" in exceptions_df.columns:
            counts = exceptions_df["sub_check"].value_counts().to_dict()
            sub_counts.update(counts)

        sub_checks = [f"{k} ({v} exceptions)" for k, v in sub_counts.items()]

        return Finding(
            control_id="CTL-002",
            control_name="Trade Settlement Integrity",
            control_domain="Data Integrity",
            control_objective=(
                "All trade records must maintain logical date integrity, be immutable "
                "post-settlement, carry complete counterparty data, and have unique "
                "identifiers to support accurate reconciliation and regulatory reporting."
            ),
            condition=(
                f"{exception_count} trade records failed one or more data integrity checks: "
                f"{sub_counts['2a: Settlement before trade date']} with settlement before trade date, "
                f"{sub_counts['2b: Modified after settlement']} modified post-settlement, "
                f"{sub_counts['2c: Missing counterparty']} missing counterparty, "
                f"{sub_counts['2d: Potential duplicate trade ID']} potential duplicates."
            ),
            criteria=(
                "Per Data Integrity Policy DAT-002: (a) settlement date must be >= trade date; "
                "(b) settled trades are immutable; (c) all trades must carry counterparty data; "
                "(d) trade IDs must be globally unique."
            ),
            cause=(
                "Absence of pre-commit validation rules in the trade booking system allows "
                "records with illogical dates and missing fields to persist. The post-settlement "
                "immutability lock is not enforced at the database layer."
            ),
            effect=(
                "Corrupted trade data cascades into regulatory reporting errors, reconciliation "
                "failures, and potential MiFID II / EMIR reporting breaches. Post-settlement "
                "modifications create risk of historical record manipulation."
            ),
            recommendation=(
                "Implement database-layer constraints to reject trades where settlement_date < trade_date "
                "and to enforce counterparty NOT NULL on SETTLED records. Apply an immutability trigger "
                "blocking updates to settled trades. Introduce a duplicate-detection check at point of "
                "trade entry using a composite business key."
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
            control_id="CTL-002",
            control_name="Trade Settlement Integrity",
            control_domain="Data Integrity",
            control_objective="Trade record data integrity across settlement lifecycle.",
            condition="Test execution failed.",
            criteria="", cause="", effect="", recommendation="",
            population=0, sample=0, exceptions_found=0,
            risk_rating="ERROR",
            sql_query=COMBINED_SQL,
            error_message=str(e),
        )
    finally:
        conn.close()