"""
data/seed_db.py
Creates and seeds the audit SQLite database.
Deliberately injects violations into the data so control tests produce findings.
Called automatically by the dashboard on first load — not run manually.
"""

import sqlite3
import json
import os
from datetime import datetime, timedelta
import random

random.seed(42)


def initialise_database(db_path: str) -> None:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    _drop_tables(conn)
    _create_tables(conn)
    _seed_users(conn)
    _seed_trades(conn)
    _seed_access_logs(conn)
    _seed_change_log(conn)
    _seed_regulatory_reports(conn)
    conn.commit()
    conn.close()


def _drop_tables(conn):
    for t in ["trades", "users", "access_logs", "change_log", "regulatory_reports"]:
        conn.execute(f"DROP TABLE IF EXISTS {t}")


def _create_tables(conn):
    conn.executescript("""
        CREATE TABLE users (
            user_id        TEXT PRIMARY KEY,
            full_name      TEXT NOT NULL,
            role           TEXT NOT NULL,
            department     TEXT NOT NULL,
            permissions    TEXT NOT NULL,
            account_status TEXT NOT NULL DEFAULT 'ACTIVE',
            last_login     TEXT,
            is_service_account INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE trades (
            trade_id        TEXT PRIMARY KEY,
            trader_id       TEXT NOT NULL,
            approver_id     TEXT,
            instrument      TEXT NOT NULL,
            quantity        REAL NOT NULL,
            price           REAL NOT NULL,
            trade_date      TEXT NOT NULL,
            settlement_date TEXT NOT NULL,
            status          TEXT NOT NULL,
            counterparty    TEXT,
            modified_after_settlement INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE access_logs (
            log_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    TEXT NOT NULL,
            timestamp  TEXT NOT NULL,
            action     TEXT NOT NULL,
            resource   TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            success    INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE change_log (
            change_id             TEXT PRIMARY KEY,
            requestor_id          TEXT NOT NULL,
            approver_id           TEXT,
            change_type           TEXT NOT NULL,
            system_affected       TEXT NOT NULL,
            planned_window_start  TEXT,
            planned_window_end    TEXT,
            actual_execution_time TEXT NOT NULL,
            ticket_reference      TEXT,
            rollback_plan         TEXT,
            post_impl_review_done INTEGER NOT NULL DEFAULT 0,
            is_emergency          INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE regulatory_reports (
            report_id            TEXT PRIMARY KEY,
            report_type          TEXT NOT NULL,
            trade_references     TEXT NOT NULL,
            submission_timestamp TEXT NOT NULL,
            regulatory_deadline  TEXT NOT NULL,
            status               TEXT NOT NULL
        );
    """)


# ── Users (50 total) ──────────────────────────────────────────────────────────

def _seed_users(conn):
    users = []

    # 15 traders — TRADE_ENTRY only
    for i in range(1, 16):
        users.append((
            f"USR{i:04d}", f"Trader {i}", "Trader", "Asset Management",
            json.dumps(["TRADE_ENTRY", "PORTFOLIO_VIEW"]),
            "ACTIVE", _recent_login(30), 0
        ))

    # 10 approvers — TRADE_APPROVAL only
    for i in range(16, 26):
        users.append((
            f"USR{i:04d}", f"Approver {i}", "Senior Trader", "Asset Management",
            json.dumps(["TRADE_APPROVAL", "PORTFOLIO_VIEW", "REPORT_VIEW"]),
            "ACTIVE", _recent_login(14), 0
        ))

    # VIOLATION: 8 users with both TRADE_ENTRY and TRADE_APPROVAL (SoD conflict)
    for i in range(26, 34):
        users.append((
            f"USR{i:04d}", f"SoD Conflict User {i}", "Portfolio Manager", "Asset Management",
            json.dumps(["TRADE_ENTRY", "TRADE_APPROVAL", "PORTFOLIO_VIEW"]),
            "ACTIVE", _recent_login(7), 0
        ))

    # 6 active admins
    for i in range(1, 7):
        users.append((
            f"ADM{i:04d}", f"SysAdmin {i}", "System Administrator", "Technology",
            json.dumps(["ADMIN", "SYSTEM_CONFIG", "AUDIT_READ"]),
            "ACTIVE", _recent_login(5), 0
        ))

    # VIOLATION: 4 dormant privileged accounts (90+ days inactive, still ACTIVE)
    for i in range(7, 11):
        last = (datetime.utcnow() - timedelta(days=random.randint(95, 180))).isoformat()
        users.append((
            f"ADM{i:04d}", f"Dormant Admin {i}", "System Administrator", "Technology",
            json.dumps(["ADMIN", "SYSTEM_CONFIG"]),
            "ACTIVE", last, 0
        ))

    # 3 service accounts
    for i in range(1, 4):
        users.append((
            f"SVC{i:04d}", f"svc-process-{i}", "Service Account", "Technology",
            json.dumps(["BATCH_PROCESS", "DB_READ"]),
            "ACTIVE", None, 1
        ))

    conn.executemany("INSERT INTO users VALUES (?,?,?,?,?,?,?,?)", users)


# ── Trades (200 clean + violations) ───────────────────────────────────────────

def _seed_trades(conn):
    instruments   = ["AAPL", "MSFT", "GOOGL", "JPM", "BND", "SPY", "QQQ", "GLD"]
    counterparties = ["Barclays", "HSBC", "JPMorgan", "Deutsche Bank", "UBS", "Citi"]
    statuses      = ["SETTLED", "PENDING", "CANCELLED"]
    trader_ids    = [f"USR{i:04d}" for i in range(1, 16)]
    approver_ids  = [f"USR{i:04d}" for i in range(16, 26)]
    base          = datetime(2024, 1, 1)
    trades        = []

    # 200 clean trades
    for i in range(1, 201):
        td = base + timedelta(days=random.randint(0, 300))
        trades.append((
            f"TRD{i:06d}",
            random.choice(trader_ids), random.choice(approver_ids),
            random.choice(instruments),
            round(random.uniform(100, 20000), 2),
            round(random.uniform(10, 500), 4),
            td.date().isoformat(),
            (td + timedelta(days=2)).date().isoformat(),
            random.choices(statuses, weights=[70, 25, 5])[0],
            random.choice(counterparties), 0
        ))

    # VIOLATION: settlement before trade date (6 records)
    for i in range(201, 207):
        td = base + timedelta(days=random.randint(0, 200))
        sd = td - timedelta(days=random.randint(1, 4))
        trades.append((
            f"TRD{i:06d}",
            random.choice(trader_ids), random.choice(approver_ids),
            random.choice(instruments),
            round(random.uniform(100, 20000), 2),
            round(random.uniform(10, 500), 4),
            td.date().isoformat(), sd.date().isoformat(),
            "SETTLED", random.choice(counterparties), 0
        ))

    # VIOLATION: missing counterparty (5 records)
    for i in range(207, 212):
        td = base + timedelta(days=random.randint(0, 200))
        trades.append((
            f"TRD{i:06d}",
            random.choice(trader_ids), random.choice(approver_ids),
            random.choice(instruments),
            round(random.uniform(100, 20000), 2),
            round(random.uniform(10, 500), 4),
            td.date().isoformat(), (td + timedelta(days=2)).date().isoformat(),
            "SETTLED", None, 0
        ))

    # VIOLATION: modified after settlement (5 records)
    for i in range(212, 217):
        td = base + timedelta(days=random.randint(0, 200))
        trades.append((
            f"TRD{i:06d}",
            random.choice(trader_ids), random.choice(approver_ids),
            random.choice(instruments),
            round(random.uniform(100, 20000), 2),
            round(random.uniform(10, 500), 4),
            td.date().isoformat(), (td + timedelta(days=2)).date().isoformat(),
            "SETTLED", random.choice(counterparties), 1
        ))

    # VIOLATION: duplicate business keys (4 pairs = 4 _DUP records)
    for i in range(217, 221):
        td = base + timedelta(days=50)
        row = (
            f"TRD{i:06d}",
            random.choice(trader_ids), random.choice(approver_ids),
            "AAPL", 1000.0, 150.0,
            td.date().isoformat(), (td + timedelta(days=2)).date().isoformat(),
            "SETTLED", "Barclays", 0
        )
        trades.append(row)
        trades.append((f"TRD{i:06d}_DUP",) + row[1:])

    conn.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?)", trades)


# ── Access Logs (80 clean + violations) ───────────────────────────────────────

def _seed_access_logs(conn):
    logs       = []
    admin_ids  = [f"ADM{i:04d}" for i in range(1, 11)]   # all 10 admins
    active_adm = [f"ADM{i:04d}" for i in range(1, 7)]    # 6 active
    svc_ids    = [f"SVC{i:04d}" for i in range(1, 4)]
    actions    = ["READ", "WRITE", "EXECUTE", "LOGIN"]
    resources  = ["TRADE_DB", "USER_MGMT", "REPORT_ENGINE", "CONFIG"]

    # 80 clean business-hours access events
    for _ in range(80):
        logs.append((
            random.choice(admin_ids), _business_hours_timestamp(),
            random.choice(actions), random.choice(resources),
            _random_ip(), 1
        ))

    # VIOLATION: after-hours privileged access — 10 records
    for _ in range(10):
        logs.append((
            random.choice(active_adm), _after_hours_timestamp(),
            "WRITE", "TRADE_DB", _random_ip(), 1
        ))

    # VIOLATION: service accounts with interactive logins — 6 records
    for _ in range(6):
        logs.append((
            random.choice(svc_ids), _business_hours_timestamp(),
            "LOGIN", "USER_PORTAL", _random_ip(), 1
        ))

    conn.executemany(
        "INSERT INTO access_logs (user_id, timestamp, action, resource, ip_address, success) VALUES (?,?,?,?,?,?)",
        logs
    )


# ── Change Log (25 clean + violations) ────────────────────────────────────────

def _seed_change_log(conn):
    changes    = []
    admin_ids  = [f"ADM{i:04d}" for i in range(1, 7)]
    systems    = ["TRADE_ENGINE", "RISK_CALC", "REPORT_DB", "USER_AUTH", "DATA_LAKE"]
    chg_types  = ["PATCH", "CONFIG_UPDATE", "SCHEMA_CHANGE", "DEPLOYMENT"]
    win_start  = "2024-06-15T22:00:00"
    win_end    = "2024-06-16T02:00:00"

    # 25 clean changes within approved window
    for i in range(1, 26):
        changes.append((
            f"CHG{i:05d}",
            random.choice(admin_ids), random.choice(admin_ids),
            random.choice(chg_types), random.choice(systems),
            win_start, win_end, "2024-06-15T23:00:00",
            f"RITM{random.randint(100000, 999999)}",
            "Rollback: restore previous config", 1, 0
        ))

    # VIOLATION: outside approved window (8 records)
    for i in range(26, 34):
        changes.append((
            f"CHG{i:05d}",
            random.choice(admin_ids), random.choice(admin_ids),
            random.choice(chg_types), random.choice(systems),
            win_start, win_end, "2024-06-16T14:30:00",
            f"RITM{random.randint(100000, 999999)}",
            "Rollback: restore previous config", 1, 0
        ))

    # VIOLATION: emergency with no post-impl review (5 records)
    for i in range(34, 39):
        changes.append((
            f"CHG{i:05d}",
            random.choice(admin_ids), random.choice(admin_ids),
            "EMERGENCY_PATCH", random.choice(systems),
            None, None, "2024-06-10T03:15:00",
            f"RITM{random.randint(100000, 999999)}",
            "Rollback: restore backup", 0, 1
        ))

    # VIOLATION: no ticket reference (4 records)
    for i in range(39, 43):
        changes.append((
            f"CHG{i:05d}",
            random.choice(admin_ids), random.choice(admin_ids),
            random.choice(chg_types), random.choice(systems),
            win_start, win_end, "2024-06-15T23:30:00",
            None, "Rollback: manual", 1, 0
        ))

    conn.executemany("INSERT INTO change_log VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", changes)


# ── Regulatory Reports (10 reports, 2 late + coverage gap) ───────────────────

def _seed_regulatory_reports(conn):
    reports      = []
    # 160 trades split into 8 batches of 20 — trades TRD000161–TRD000200 left unreported
    reportable   = [f"TRD{i:06d}" for i in range(1, 161)]
    batch_size   = 20
    batches      = [reportable[i:i+batch_size] for i in range(0, len(reportable), batch_size)]
    base_dl      = datetime(2024, 1, 3)

    for idx, batch in enumerate(batches):
        rid      = f"RPT{idx+1:04d}"
        deadline = (base_dl + timedelta(days=idx * 14)).isoformat()

        if idx < 6:
            # On-time
            submission = (datetime.fromisoformat(deadline) - timedelta(hours=3)).isoformat()
            status     = "SUBMITTED"
        else:
            # VIOLATION: 2 late submissions
            submission = (datetime.fromisoformat(deadline) + timedelta(days=random.randint(2, 5))).isoformat()
            status     = "LATE"

        reports.append((
            rid, "MiFID_II_TRADE_REPORT",
            json.dumps(batch), submission, deadline, status
        ))

    # Trades TRD000161–TRD000200 are deliberately omitted from all reports
    # CTL-005 coverage gap test will surface these 40 unreported trades.

    conn.executemany("INSERT INTO regulatory_reports VALUES (?,?,?,?,?,?)", reports)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _recent_login(days: int) -> str:
    return (datetime.utcnow() - timedelta(days=random.randint(1, days))).isoformat()

def _business_hours_timestamp() -> str:
    dt = datetime(2024, 6, 10) + timedelta(days=random.randint(0, 150))
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt.replace(hour=random.randint(8, 17), minute=random.randint(0, 59)).isoformat()

def _after_hours_timestamp() -> str:
    dt = datetime(2024, 6, 10) + timedelta(days=random.randint(0, 150))
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt.replace(hour=random.randint(0, 5), minute=random.randint(0, 59)).isoformat()

def _random_ip() -> str:
    return f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"