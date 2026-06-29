"""
audit/runner.py
Orchestrates all five control test suites.
Returns a list of Finding objects — one per control domain.
Called once per dashboard load; results are cached via st.cache_data.
"""

import importlib
import sys
import os
from typing import List
from datetime import datetime

from .finding import Finding

# Ensure the tests package is importable regardless of working directory
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_TEST_MODULES = [
    "tests.test_sod",
    "tests.test_trade_integrity",
    "tests.test_privileged_access",
    "tests.test_change_mgmt",
    "tests.test_reg_reporting",
]


def run_all_tests(db_path: str) -> List[Finding]:
    """
    Import and execute each control test module.
    If a module raises an unhandled exception, wraps it as an ERROR Finding
    so the dashboard never crashes — it just shows what went wrong.
    """
    findings: List[Finding] = []

    for module_name in _TEST_MODULES:
        try:
            module = importlib.import_module(module_name)
            finding = module.run(db_path)
            findings.append(finding)
        except Exception as e:
            # Fallback ERROR finding — preserves dashboard stability
            findings.append(Finding(
                control_id="CTL-ERR",
                control_name=module_name,
                control_domain="Unknown",
                control_objective="N/A",
                condition=f"Module failed to execute: {str(e)}",
                criteria="", cause="", effect="", recommendation="",
                population=0, sample=0, exceptions_found=0,
                risk_rating="ERROR",
                error_message=str(e),
                executed_at=datetime.utcnow(),
            ))

    return findings


def summary_stats(findings: List[Finding]) -> dict:
    """Aggregate stats across all findings for the dashboard header."""
    total_exceptions = sum(f.exceptions_found for f in findings)
    high_count = sum(1 for f in findings if f.risk_rating == "HIGH" and f.has_exceptions)
    medium_count = sum(1 for f in findings if f.risk_rating == "MEDIUM" and f.has_exceptions)
    clean_count = sum(1 for f in findings if not f.has_exceptions and f.risk_rating != "ERROR")
    error_count = sum(1 for f in findings if f.risk_rating == "ERROR")
    total_population = sum(f.population for f in findings)

    return {
        "total_exceptions": total_exceptions,
        "high_findings": high_count,
        "medium_findings": medium_count,
        "clean_controls": clean_count,
        "error_controls": error_count,
        "total_population": total_population,
        "controls_tested": len(findings),
    }