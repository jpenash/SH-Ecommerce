import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_reconciliation_dashboard():
    st.subheader("Reconciliation Dashboard")

    # -------------------------
    # LOAD DATA
    # -------------------------
    orders_query = text("""
        SELECT
            marketplace,
            order_id,
            net_amount,
            revenue
        FROM orders
    """)

    temu_payments_query = text("""
        SELECT
            order_id,
            total_amount
        FROM temu_payment_transactions
        WHERE transaction_type = 'order payment'
    """)

    ml_payments_query = text("""
        SELECT
            order_id,
            amount
        FROM mercadolibre_financial_transactions
    """)

    amazon_payments_query = text("""
        SELECT
            total_amount
        FROM amazon_financial_transactions
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)

        try:
            temu_df = pd.read_sql(temu_payments_query, conn)
        except:
            temu_df = pd.DataFrame(columns=["order_id", "total_amount"])

        try:
            ml_df = pd.read_sql(ml_payments_query, conn)
        except:
            ml_df = pd.DataFrame(columns=["order_id", "amount"])

        try:
            amazon_df = pd.read_sql(amazon_payments_query, conn)
        except:
            amazon_df = pd.DataFrame(columns=["total_amount"])

    if orders_df.empty:
        st.warning("No orders found.")
        return

    # -------------------------
    # CLEAN
    # -------------------------
    orders_df["marketplace"] = orders_df["marketplace"].fillna("").astype(str).str.strip()
    orders_df["order_id"] = orders_df["order_id"].fillna("").astype(str).str.strip()

    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)

    orders_df["expected"] = orders_df["net_amount"]
    orders_df.loc[orders_df["expected"] == 0, "expected"] = orders_df["revenue"]

    # -------------------------
    # TEMU RECON
    # -------------------------
    temu_orders = orders_df[orders_df["marketplace"] == "Temu"]

    temu_df["order_id"] = temu_df["order_id"].astype(str).str.strip()
    temu_df["total_amount"] = pd.to_numeric(temu_df["total_amount"], errors="coerce").fillna(0)

    temu_merged = temu_orders.merge(temu_df, on="order_id", how="left")

    temu_merged["paid"] = temu_merged["total_amount"].fillna(0)
    temu_merged["diff"] = temu_merged["paid"] - temu_merged["expected"]

    # -------------------------
    # ML RECON
    # -------------------------
    ml_orders = orders_df[orders_df["marketplace"] == "Mercado Libre"]

    ml_df["order_id"] = ml_df["order_id"].astype(str).str.strip()
    ml_df["amount"] = pd.to_numeric(ml_df["amount"], errors="coerce").fillna(0)

    ml_merged = ml_orders.merge(ml_df, on="order_id", how="left")

    ml_merged["paid"] = ml_merged["amount"].fillna(0)
    ml_merged["diff"] = ml_merged["paid"] - ml_merged["expected"]

    # -------------------------
    # AMAZON (TOTAL ONLY)
    # -------------------------
    amazon_orders = orders_df[orders_df["marketplace"] == "Amazon"]

    amazon_expected = amazon_orders["expected"].sum()
    amazon_paid = pd.to_numeric(amazon_df["total_amount"], errors="coerce").fillna(0).sum()
    amazon_diff = amazon_paid - amazon_expected

    # -------------------------
    # SUMMARY
    # -------------------------
    summary = pd.DataFrame([
        {
            "marketplace": "Amazon",
            "expected": amazon_expected,
            "paid": amazon_paid,
            "difference": amazon_diff
        },
        {
            "marketplace": "Temu",
            "expected": temu_merged["expected"].sum(),
            "paid": temu_merged["paid"].sum(),
            "difference": temu_merged["diff"].sum()
        },
        {
            "marketplace": "Mercado Libre",
            "expected": ml_merged["expected"].sum(),
            "paid": ml_merged["paid"].sum(),
            "difference": ml_merged["diff"].sum()
        }
    ])

    for col in ["expected", "paid", "difference"]:
        summary[col] = summary[col].round(2)

    # -------------------------
    # KPIs
    # -------------------------
    k1, k2, k3 = st.columns(3)
    k1.metric("Expected", f"${summary['expected'].sum():,.2f}")
    k2.metric("Received", f"${summary['paid'].sum():,.2f}")
    k3.metric("Difference", f"${summary['difference'].sum():,.2f}")

    st.divider()

    # -------------------------
    # TABLE
    # -------------------------
    st.subheader("Reconciliation by Marketplace")
    st.dataframe(summary, use_container_width=True, hide_index=True)

    st.divider()

    # -------------------------
    # ALERTS
    # -------------------------
    st.subheader("Alerts")

    missing_temu = temu_merged[temu_merged["paid"] == 0]
    missing_ml = ml_merged[ml_merged["paid"] == 0]

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### Missing Payments - Temu")
        if missing_temu.empty:
            st.success("No missing payments")
        else:
            st.dataframe(missing_temu[["order_id", "expected"]], use_container_width=True)

    with col2:
        st.markdown("### Missing Payments - Mercado Libre")
        if missing_ml.empty:
            st.success("No missing payments")
        else:
            st.dataframe(ml_merged[["order_id", "expected"]], use_container_width=True)