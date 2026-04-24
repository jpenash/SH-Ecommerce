import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from db import engine


def show_temu_dashboard():
    st.subheader("Temu Dashboard")

    query = text("""
        SELECT
            date,
            order_id,
            sku,
            units,
            revenue,
            sales_order,
            invoice_number
        FROM orders
        WHERE marketplace = 'Temu'
        ORDER BY date DESC
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        st.warning("No Temu orders found.")
        return

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)

    df["invoice_number_clean"] = df["invoice_number"].fillna("").astype(str).str.strip()
    df["has_invoice"] = df["invoice_number_clean"] != ""

    total_revenue = df["revenue"].sum()
    total_units = df["units"].sum()
    total_orders = df["order_id"].nunique()
    total_sales_orders = df["sales_order"].dropna().nunique()

    pending_invoice_df = df[~df["has_invoice"]]
    orders_without_invoice = pending_invoice_df["order_id"].nunique()
    revenue_without_invoice = pending_invoice_df["revenue"].sum()

    col1, col2, col3 = st.columns(3)
    col1.metric("Revenue", f"${total_revenue:,.2f}")
    col2.metric("Units", int(total_units))
    col3.metric("Orders", total_orders)

    col4, col5, col6 = st.columns(3)
    col4.metric("Sales Orders", total_sales_orders)
    col5.metric("Orders Without Invoice", orders_without_invoice)
    col6.metric("Revenue Without Invoice", f"${revenue_without_invoice:,.2f}")

    st.divider()

    st.subheader("Revenue by Day")
    revenue_by_day = (
        df.dropna(subset=["date"])
        .groupby(df["date"].dt.date)
        .agg(revenue=("revenue", "sum"))
        .reset_index()
    )
    revenue_by_day.columns = ["date", "revenue"]

    fig_day = px.line(
        revenue_by_day,
        x="date",
        y="revenue",
        markers=True
    )
    fig_day.update_layout(
        template="plotly_white",
        height=400,
        xaxis_title="Date",
        yaxis_title="Revenue"
    )
    st.plotly_chart(fig_day, use_container_width=True)

    st.divider()

    st.subheader("Revenue by Sales Order")
    sales_order_summary = (
        df.groupby("sales_order", dropna=False)
        .agg(
            revenue=("revenue", "sum"),
            units=("units", "sum"),
            orders=("order_id", "nunique")
        )
        .reset_index()
        .sort_values("revenue", ascending=False)
    )

    st.dataframe(
        sales_order_summary,
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    st.subheader("Top SKUs")
    top_skus = (
        df.groupby("sku", dropna=False)
        .agg(
            units=("units", "sum"),
            revenue=("revenue", "sum"),
            orders=("order_id", "nunique")
        )
        .reset_index()
        .sort_values("revenue", ascending=False)
        .head(20)
    )

    st.dataframe(
        top_skus,
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    st.subheader("Pending Invoice Orders")
    pending_display = pending_invoice_df.copy()

    if "date" in pending_display.columns:
        pending_display["date"] = pending_display["date"].dt.strftime("%Y-%m-%d")

    st.dataframe(
        pending_display[
            [
                "date",
                "order_id",
                "sku",
                "units",
                "revenue",
                "sales_order",
                "invoice_number"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )