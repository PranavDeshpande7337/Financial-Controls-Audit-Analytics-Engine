# Financial Controls Audit Analytics Engine (FCAAE)

A SQL-driven audit analytics tool that automates IT General Computer Controls (ITGCC) testing for a mock financial services trading environment. Runs five control test suites against a SQLite database, produces structured audit findings, and surfaces results through a Streamlit dashboard.

---

## Quick Start

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

The database seeds itself on first load. No manual setup required.

---

## Project Structure

```
├── data/seed_db.py               # Creates and seeds the SQLite database
├── database/audit_db.sqlite      # Generated at runtime — gitignored
├── tests/
│   ├── test_sod.py               # CTL-001: Segregation of Duties
│   ├── test_trade_integrity.py   # CTL-002: Trade Settlement Integrity
│   ├── test_privileged_access.py # CTL-003: Privileged Access Review
│   ├── test_change_mgmt.py       # CTL-004: Change Management Compliance
│   └── test_reg_reporting.py     # CTL-005: Regulatory Reporting Completeness
├── audit/
│   ├── finding.py                # Finding dataclass — core data model
│   ├── runner.py                 # Orchestrates all five test suites
│   └── export.py                 # CSV evidence export
├── dashboard/app.py              # Streamlit dashboard
└── evidence/                     # Runtime CSV exports — gitignored
```

---

## The Database

Five tables seeded with realistic mock data and deliberate violations.

| Table | Rows | Used by |
|---|---|---|
| `users` | 46 | CTL-001, CTL-003 |
| `trades` | 224 | CTL-002, CTL-005 |
| `access_logs` | 96 | CTL-003 |
| `change_log` | 42 | CTL-004 |
| `regulatory_reports` | 8 | CTL-005 |

**Design notes:** SQLite has no native boolean, date, or array types. Booleans are stored as integers (0/1). Dates are ISO text strings (`2024-03-15`) — ISO format sorts alphabetically and chronologically identically, so string comparisons like `settlement_date < trade_date` work correctly. Permissions and trade references are JSON arrays stored as text.

---

## The Five Control Tests

Each test module exposes `run(db_path) -> Finding`. SQL queries are stored as module-level string constants so the dashboard's evidence panel displays exactly what was executed.

All tests use full-population testing — sample = population = 100% coverage. Data analytics eliminates the need for sampling.

---

### CTL-001 — Segregation of Duties
**Domain:** Access Control | **Risk:** HIGH | **Exceptions:** 8/33 (24.2%)

Finds users holding both `TRADE_ENTRY` and `TRADE_APPROVAL` permissions simultaneously. These must be mutually exclusive — a single person who can enter and approve their own trades has unchecked ability to commit fraud.

```sql
SELECT user_id, full_name, role, department, permissions
FROM users
WHERE permissions LIKE '%TRADE_ENTRY%'
  AND permissions LIKE '%TRADE_APPROVAL%'
  AND account_status = 'ACTIVE'
  AND is_service_account = 0
```

---

### CTL-002 — Trade Settlement Integrity
**Domain:** Data Integrity | **Risk:** HIGH | **Exceptions:** 20/224 (8.9%)

Four sub-checks validating trade record integrity:

| Sub-check | Logic | Exceptions |
|---|---|---|
| 2a: Settlement before trade date | `settlement_date < trade_date` | 6 |
| 2b: Modified after settlement | `modified_after_settlement = 1 AND status = 'SETTLED'` | 5 |
| 2c: Missing counterparty | `counterparty IS NULL OR TRIM(counterparty) = ''` | 5 |
| 2d: Duplicate trade IDs | `trade_id LIKE '%_DUP'` | 4 |

---

### CTL-003 — Privileged Access Review
**Domain:** Access Control | **Risk:** HIGH | **Exceptions:** 20/96 (20.8%)

Three sub-checks on admin and service accounts. Population is access log events (not users) — exceptions and population must be in the same unit.

| Sub-check | Logic | Exceptions |
|---|---|---|
| 3a: After-hours access | `CAST(strftime('%H', timestamp) AS INTEGER) < 6 OR >= 22` | 10 |
| 3b: Service account login | `is_service_account = 1 AND action = 'LOGIN'` | 6 |
| 3c: Dormant accounts | `(julianday('now') - julianday(last_login)) > 90` | 4 |

Sub-checks 3a and 3b JOIN `access_logs` to `users` to combine event data with permission data.

---

### CTL-004 — Change Management Compliance
**Domain:** IT General Controls | **Risk:** MEDIUM | **Exceptions:** 17/42 (40.5%)

| Sub-check | Logic | Exceptions |
|---|---|---|
| 4a: Outside approved window | `actual_execution_time > planned_window_end` | 8 |
| 4b: Emergency, no post-impl review | `is_emergency = 1 AND post_impl_review_done = 0` | 5 |
| 4c: No ticket reference | `ticket_reference IS NULL OR TRIM(ticket_reference) = ''` | 4 |

---

### CTL-005 — Regulatory Reporting Completeness
**Domain:** Regulatory Compliance | **Risk:** HIGH | **Exceptions:** 66/224 (29.5%)

| Sub-check | Logic | Exceptions |
|---|---|---|
| 5a: Late submissions | `submission_timestamp > regulatory_deadline` | 2 |
| 5b: Unreported trades | Python set subtraction (see below) | 40 |

Sub-check 5b cannot be done in SQL because `trade_references` is a JSON array stored as text. Python expands the arrays from all submitted reports into a set, then subtracts from the full set of trade IDs to find the gap:

```python
reported_ids = set()
for row in reports_df.iterrows():
    reported_ids.update(json.loads(row["trade_references"]))

unreported = set(all_trade_ids) - reported_ids
```

---

## Audit Finding Structure

Every test returns a `Finding` dataclass in the standard internal audit format:

```
Control Objective  What the control is designed to achieve
Condition          What the auditor observed
Criteria           What policy says should be the case
Cause              Why the gap exists
Effect             The business risk if it persists
Recommendation     What management should do
─────────────────────────────────────────────
Population         Total records in scope
Sample             Records tested (always 100%)
Exceptions         Records that failed the control
Exception rate     Exceptions / sample × 100
Risk rating        HIGH | MEDIUM | LOW
Evidence           Exception records DataFrame + SQL query
```

---

## Dashboard

Four sections, all native Streamlit components:

| Section | Content |
|---|---|
| 01 Control Health | `st.metric` per control — exception count, rate, risk rating |
| 02 Risk Distribution | Plotly bar chart — exceptions by domain, coloured by risk |
| 03 Finding Detail | `st.expander` per finding — full CCCEE, exception table, CSV download |
| 04 SQL Evidence | Selectbox + `st.code` — exact SQL executed for each control |

Sidebar buttons: **Re-run all tests** (clears cache, re-executes SQL) and **Re-seed database** (deletes and regenerates the SQLite file).

---

*Financial Controls Audit Analytics Engine — Internal Audit · Technology Audit Division*