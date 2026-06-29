"""
audit/export.py
Converts a Finding's exception records to CSV bytes for Streamlit download.
No file system writes — Streamlit serves the bytes directly in the browser.
"""

import io
from .finding import Finding


def finding_to_csv_bytes(finding: Finding) -> bytes:
    """
    Returns the exception_records DataFrame as UTF-8 CSV bytes.
    Used with st.download_button — no disk writes required.
    """
    if finding.exception_records.empty:
        # Return a minimal CSV explaining there are no exceptions
        return b"No exceptions found for this control test.\n"

    buffer = io.StringIO()
    finding.exception_records.to_csv(buffer, index=False)
    return buffer.getvalue().encode("utf-8")


def finding_to_evidence_header(finding: Finding) -> str:
    """
    Returns a plain-text audit evidence header to prepend to the CSV.
    Mirrors the format Goldman auditors use for workpaper documentation.
    """
    return (
        f"AUDIT EVIDENCE — {finding.control_name}\n"
        f"Control ID     : {finding.control_id}\n"
        f"Executed at    : {finding.executed_at.strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        f"Population     : {finding.population:,}\n"
        f"Sample         : {finding.sample:,}\n"
        f"Exceptions     : {finding.exceptions_found:,}\n"
        f"Exception rate : {finding.exception_rate}%\n"
        f"Risk rating    : {finding.risk_rating}\n"
        f"{'─' * 60}\n"
    )


def full_evidence_csv_bytes(finding: Finding) -> bytes:
    """
    Returns header + exception records as a single CSV-compatible byte string.
    """
    header = finding_to_evidence_header(finding)
    data = finding_to_csv_bytes(finding).decode("utf-8")
    return (header + data).encode("utf-8")