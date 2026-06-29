"""
dashboard/app.py
Financial Controls Audit Analytics Engine — Streamlit Dashboard
Run with: streamlit run dashboard/app.py
"""

import sys
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from data.seed_db import initialise_database
from audit.runner import run_all_tests, summary_stats
from audit.export import full_evidence_csv_bytes

DB_PATH = os.path.join(_ROOT, "database", "audit_db.sqlite")

st.set_page_config(
    page_title="Financial Controls Audit Analytics Engine",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Data loading ──────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner=False)
def get_db():
    if not os.path.exists(DB_PATH):
        initialise_database(DB_PATH)
    return DB_PATH

@st.cache_data(show_spinner=False)
def load_findings():
    return run_all_tests(get_db())

# ── Helpers ───────────────────────────────────────────────────────────────────

RISK_EMOJI = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢", "ERROR": "⚠️"}

def risk_colour(finding):
    if finding.error_message:   return "inverse"
    if not finding.has_exceptions: return "off"
    if finding.risk_rating == "HIGH":   return "normal"
    return "inverse"

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    with st.spinner("Running control test suites…"):
        findings = load_findings()

    stats = summary_stats(findings)

    # ── Header ────────────────────────────────────────────────────────────────
    st.title("🏦 Financial Controls Audit Analytics Engine")
    st.caption(f"Internal Audit · Technology Audit Division  |  Audit run: {findings[0].executed_at.strftime('%Y-%m-%d %H:%M UTC')}  |  Records scanned: {stats['total_population']:,}")
    st.divider()

    # ── Summary metrics ───────────────────────────────────────────────────────
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Controls Tested",    stats["controls_tested"])
    c2.metric("🔴 High Findings",   stats["high_findings"])
    c3.metric("🟡 Medium Findings", stats["medium_findings"])
    c4.metric("🟢 Clean Controls",  stats["clean_controls"])
    c5.metric("Total Exceptions",   stats["total_exceptions"])
    st.divider()

    # ── 01 Control Health Overview ────────────────────────────────────────────
    st.subheader("01 · Control Health Overview")
    cols = st.columns(len(findings))
    for col, f in zip(cols, findings):
        emoji = RISK_EMOJI.get(f.risk_rating, "⚪")
        label = "CLEAN" if not f.has_exceptions and not f.error_message else f.risk_rating
        col.metric(
            label=f"{f.control_id} · {f.control_name}",
            value=f"{f.exceptions_found} exceptions",
            delta=f"{f.exception_rate}% · {label}",
            delta_color=risk_colour(f),
        )
    st.divider()

    # ── 02 Risk Distribution ──────────────────────────────────────────────────
    st.subheader("02 · Risk Distribution")
    colour_map = {"HIGH": "#ef4444", "MEDIUM": "#f59e0b", "LOW": "#10b981", "ERROR": "#6366f1"}
    fig = go.Figure(go.Bar(
        x=[f.control_name for f in findings],
        y=[f.exceptions_found for f in findings],
        marker_color=[colour_map.get(f.risk_rating, "#64748b") for f in findings],
        text=[f"{f.exceptions_found} ({f.exception_rate}%)" for f in findings],
        textposition="outside",
        hovertemplate="<b>%{x}</b><br>Exceptions: %{y}<extra></extra>",
    ))
    fig.update_layout(
        height=300,
        margin=dict(l=0, r=0, t=20, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(tickfont=dict(size=11)),
        yaxis=dict(title="Exception Count", gridcolor="#e2e8f0"),
        bargap=0.4,
    )
    st.plotly_chart(fig, use_container_width=True)
    st.divider()

    # ── 03 Finding Detail ─────────────────────────────────────────────────────
    st.subheader("03 · Finding Detail")
    for f in findings:
        emoji = RISK_EMOJI.get(f.risk_rating, "⚪")
        label = "CLEAN — no exceptions" if not f.has_exceptions and not f.error_message else f"{f.exceptions_found} exceptions · {f.risk_rating}"

        with st.expander(f"{emoji}  {f.control_id} · {f.control_name}  —  {label}", expanded=f.has_exceptions):

            # Stats row
            s1, s2, s3, s4, s5 = st.columns(5)
            s1.metric("Population",     f"{f.population:,}")
            s2.metric("Sample",         f"{f.sample:,}")
            s3.metric("Exceptions",     f"{f.exceptions_found:,}")
            s4.metric("Exception Rate", f"{f.exception_rate}%")
            s5.metric("Risk Rating",    f.risk_rating)

            if f.error_message:
                st.error(f"Test execution error: {f.error_message}")
                continue

            # Sub-checks
            if f.sub_checks:
                st.caption("**Sub-checks performed**")
                for sc in f.sub_checks:
                    st.caption(f"· {sc}")

            st.divider()

            # CCCEE in two columns
            left, right = st.columns(2)
            with left:
                st.markdown("**Control Objective**")
                st.write(f.control_objective)
                st.markdown("**Condition**")
                st.write(f.condition)
                st.markdown("**Criteria**")
                st.write(f.criteria)
            with right:
                st.markdown("**Cause**")
                st.write(f.cause)
                st.markdown("**Effect**")
                st.write(f.effect)
                st.markdown("**Recommendation**")
                st.write(f.recommendation)

            st.divider()

            # Exception table + download
            if not f.exception_records.empty:
                st.caption(f"**Exception Population** — {len(f.exception_records)} records")
                st.dataframe(f.exception_records, use_container_width=True, hide_index=True)
                st.download_button(
                    label="⬇  Download evidence CSV",
                    data=full_evidence_csv_bytes(f),
                    file_name=f"evidence_{f.control_id}_{f.executed_at.strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv",
                    key=f"dl_{f.control_id}",
                )
            else:
                st.success("No exceptions found. Control is operating effectively.")

    st.divider()

    # ── 04 SQL Evidence Panel ─────────────────────────────────────────────────
    st.subheader("04 · SQL Evidence Panel")
    st.caption("The exact SQL queries executed during this audit run — methodology documentation and testing evidence for each control.")

    options = {f"{f.control_id} · {f.control_name}": f for f in findings}
    selected = options[st.selectbox("Select control", list(options.keys()), label_visibility="collapsed")]

    e1, e2, e3 = st.columns(3)
    e1.metric("Population",     f"{selected.population:,}")
    e2.metric("Exceptions",     f"{selected.exceptions_found:,}")
    e3.metric("Exception Rate", f"{selected.exception_rate}%")
    st.code(selected.sql_query, language="sql")
    st.caption(f"Executed: {selected.executed_at.strftime('%Y-%m-%d %H:%M:%S UTC')}")

    # ── Sidebar ───────────────────────────────────────────────────────────────
    with st.sidebar:
        st.markdown("### Controls")
        if st.button("🔄  Re-run all tests", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
        if st.button("🗃  Re-seed database", use_container_width=True):
            st.cache_data.clear()
            st.cache_resource.clear()
            if os.path.exists(DB_PATH):
                os.remove(DB_PATH)
            st.rerun()
        st.divider()
        st.caption("Financial Controls Audit Analytics Engine\nInternal Audit · Technology Audit Division")

if __name__ == "__main__":
    main()