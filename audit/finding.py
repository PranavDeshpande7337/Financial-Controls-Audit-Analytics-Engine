"""
audit/finding.py
Core data model for audit findings.
Every control test returns a Finding object — this is the contract
between the test layer and the dashboard presentation layer.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
import pandas as pd


@dataclass
class Finding:
    # Identity
    control_id: str              # e.g. "CTL-001"
    control_name: str            # e.g. "Segregation of Duties"
    control_domain: str          # e.g. "Access Control"

    # Audit methodology fields (condition/criteria/cause/effect/recommendation)
    control_objective: str
    condition: str
    criteria: str
    cause: str
    effect: str
    recommendation: str

    # Testing statistics
    population: int
    sample: int
    exceptions_found: int

    # Risk
    risk_rating: str             # "HIGH" | "MEDIUM" | "LOW" | "ERROR"

    # Evidence
    exception_records: pd.DataFrame = field(default_factory=pd.DataFrame)
    sql_query: str = ""
    sub_checks: list = field(default_factory=list)  # list of sub-check labels for multi-query tests

    # Runtime metadata
    executed_at: datetime = field(default_factory=datetime.utcnow)
    error_message: Optional[str] = None

    @property
    def has_exceptions(self) -> bool:
        return self.exceptions_found > 0

    @property
    def exception_rate(self) -> float:
        if self.sample == 0:
            return 0.0
        return round((self.exceptions_found / self.sample) * 100, 1)

    @property
    def status_colour(self) -> str:
        """Returns a colour token used by the dashboard."""
        if self.error_message:
            return "error"
        if not self.has_exceptions:
            return "green"
        if self.risk_rating == "HIGH":
            return "red"
        if self.risk_rating == "MEDIUM":
            return "amber"
        return "amber"

    @property
    def risk_emoji(self) -> str:
        mapping = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢", "ERROR": "⚠️"}
        return mapping.get(self.risk_rating, "⚪")