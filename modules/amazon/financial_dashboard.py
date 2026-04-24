import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_amazon_financial_dashboard():
    st.subheader("Amazon Financial Dashboard")

    query = text("""
        SELECT
            transaction_date,
            transaction_status,
            transaction_type,
            order_id,
            sku,
            product_details,
            total_product_charges,
            total_promotional_rebates,
            amazon_fees,
            other_amount,
            total_amount,
            currency,
            source_report_type,
            source_file_name
        FROM amazon_financial_transactions
        ORDER BY transaction_date DESC NULLS LAST, id DESC
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        st.warning("No Amazon financial data found.")
        return

    df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")

    numeric_cols = [
        "total_product_charges",
        "total_promotional_rebates",
        "amazon_fees",
        "other_amount",
        "total_amount"
    ]

    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    st.markdown("### Filters")
    col1, col2, col3 = st.columns(3)

    with col1:
        type_options = ["All"] + sorted(
            [x for x in df["transaction_type"].dropna().astype(str).unique().tolist() if x.strip()]
        )
        type_filter = st.selectbox("Transaction Type", type_options)

    with col2:
        sku_filter = st.text_input("SKU")

    with col3:
        order_filter = st.text_input("Order ID")

    filtered = df.copy()

    if type_filter != "All":
        filtered = filtered[filtered["transaction_type"] == type_filter]

    if sku_filter:
        filtered = filtered[filtered["sku"].astype(str).str.contains(sku_filter, case=False, na=False)]

    if order_filter:
        filtered = filtered[filtered["order_id"].astype(str).str.contains(order_filter, case=False, na=False)]

    if filtered.empty:
        st.warning("No data found for selected filters.")
        return

    total_net = filtered["total_amount"].sum()
    total_charges = filtered["total_product_charges"].sum()
    total_fees = filtered["amazon_fees"].sum()

    reimbursements = filtered.loc[
        filtered["transaction_type"].astype(str).str.contains("reimbursement", case=False, na=False),
        "total_amount"
    ].sum()

    service_fees = filtered.loc[
        filtered["transaction_type"].astype(str).str.contains("service fee", case=False, na=False),
        "total_amount"
    ].sum()

    colA, colB, colC, colD, colE = st.columns(5)
    colA.metric("Net Total", f"${total_net:,.2f}")
    colB.metric("Product Charges", f"${total_charges:,.2f}")
    colC.metric("Amazon Fees", f"${total_fees:,.2f}")
    colD.metric("Reimbursements", f"${reimbursements:,.2f}")
    colE.metric("Service Fees", f"${service_fees:,.2f}")

    st.divider()

    st.subheader("Totals by Transaction Type")
    summary = (
        filtered.groupby("transaction_type", dropna=False)
        .agg(
            total_amount=("total_amount", "sum"),
            total_product_charges=("total_product_charges", "sum"),
            amazon_fees=("amazon_fees", "sum"),
            count=("transaction_type", "size")
        )
        .reset_index()
        .sort_values("total_amount", ascending=False)
    )

    st.dataframe(summary, use_container_width=True, hide_index=True)

    st.divider()

    st.subheader("Net by SKU")
    sku_df = filtered[filtered["sku"].notna() & (filtered["sku"].astype(str).str.strip() != "")]
    if sku_df.empty:
        st.info("No SKU-linked Amazon financial rows found yet.")
    else:
        sku_summary = (
            sku_df.groupby("sku", dropna=False)
            .agg(
                net_amount=("total_amount", "sum"),
                product_charges=("total_product_charges", "sum"),
                amazon_fees=("amazon_fees", "sum"),
                rows=("sku", "size")
            )
            .reset_index()
            .sort_values("net_amount", ascending=False)
        )
        st.dataframe(sku_summary, use_container_width=True, hide_index=True)

    st.divider()

    display_df = filtered.copy()
    display_df["transaction_date"] = display_df["transaction_date"].dt.strftime("%Y-%m-%d")

    st.subheader("Transactions Detail")
    st.dataframe(display_df, use_container_width=True, hide_index=True)