import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_mercadolibre_financial_dashboard():
    st.subheader("Mercado Libre Financial Dashboard")

    query = text("""
        SELECT
            transaction_date,
            transaction_type,
            order_id,
            pack_id,
            description,
            amount,
            currency
        FROM mercadolibre_financial_transactions
        ORDER BY transaction_date DESC NULLS LAST
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        st.warning("No financial data found.")
        return

    # -------------------------
    # CLEAN
    # -------------------------
    df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0)

    # -------------------------
    # CATEGORIZACIÓN
    # -------------------------
    df["type_group"] = df["transaction_type"].astype(str).str.lower()

    sales = df[df["type_group"].str.contains("sale|order", na=False)]["amount"].sum()
    fees = df[df["type_group"].str.contains("fee", na=False)]["amount"].sum()
    refunds = df[df["type_group"].str.contains("refund", na=False)]["amount"].sum()

    total_net = df["amount"].sum()

    profit_estimated = total_net  # ya incluye fees y refunds

    # -------------------------
    # KPIs
    # -------------------------
    col1, col2, col3, col4, col5 = st.columns(5)

    col1.metric("Net Received", f"${total_net:,.2f}")
    col2.metric("Sales", f"${sales:,.2f}")
    col3.metric("Fees", f"${fees:,.2f}")
    col4.metric("Refunds", f"${refunds:,.2f}")
    col5.metric("Estimated Profit", f"${profit_estimated:,.2f}")

    st.divider()

    # -------------------------
    # FILTROS
    # -------------------------
    st.markdown("### Filters")

    colf1, colf2 = st.columns(2)

    with colf1:
        type_filter = st.selectbox(
            "Transaction Type",
            ["All"] + sorted(df["transaction_type"].dropna().unique().tolist())
        )

    with colf2:
        order_filter = st.text_input("Order ID")

    filtered = df.copy()

    if type_filter != "All":
        filtered = filtered[filtered["transaction_type"] == type_filter]

    if order_filter:
        filtered = filtered[
            filtered["order_id"].astype(str).str.contains(order_filter, case=False, na=False)
        ]

    # -------------------------
    # SUMMARY TABLE
    # -------------------------
    st.subheader("Totals by Transaction Type")

    summary = (
        filtered.groupby("transaction_type")
        .agg(
            total=("amount", "sum"),
            count=("transaction_type", "size")
        )
        .reset_index()
        .sort_values("total", ascending=False)
    )

    st.dataframe(summary, use_container_width=True, hide_index=True)

    st.divider()

    # -------------------------
    # DETAIL TABLE
    # -------------------------
    st.subheader("Transactions Detail")

    display_df = filtered.copy()
    display_df["transaction_date"] = display_df["transaction_date"].dt.strftime("%Y-%m-%d")

    st.dataframe(display_df, use_container_width=True, hide_index=True)