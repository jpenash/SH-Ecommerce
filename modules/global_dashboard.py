import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from db import engine


def show_global_dashboard():
    st.subheader("Global Dashboard")

    query = text("""
        SELECT
            date,
            marketplace,
            order_id,
            sku,
            units,
            revenue,
            sales_order,
            invoice_number
        FROM orders
        ORDER BY date DESC
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        st.warning("No orders found.")
        return

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)

    total_revenue = df["revenue"].sum()
    total_units = df["units"].sum()
    total_orders = df["order_id"].nunique()
    total_marketplaces = df["marketplace"].dropna().nunique()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Revenue", f"${total_revenue:,.2f}")
    col2.metric("Units", int(total_units))
    col3.metric("Orders", total_orders)
    col4.metric("Marketplaces", total_marketplaces)

    st.divider()

    st.subheader("Revenue by Marketplace")
    marketplace_summary = (
        df.groupby("marketplace", dropna=False)
        .agg(
            revenue=("revenue", "sum"),
            units=("units", "sum"),
            orders=("order_id", "nunique")
        )
        .reset_index()
        .sort_values("revenue", ascending=False)
    )

    fig_marketplace = px.bar(
        marketplace_summary,
        x="marketplace",
        y="revenue",
        text_auto=True
    )
    fig_marketplace.update_layout(
        template="plotly_white",
        height=400,
        xaxis_title="Marketplace",
        yaxis_title="Revenue"
    )
    st.plotly_chart(fig_marketplace, use_container_width=True)

    st.dataframe(
        marketplace_summary,
        use_container_width=True,
        hide_index=True
    )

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

    st.subheader("Top 20 SKUs")
    top_skus = (
        df.groupby(["marketplace", "sku"], dropna=False)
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

    st.subheader("Revenue by Sales Order")
    so_df = df[df["sales_order"].notna() & (df["sales_order"].astype(str).str.strip() != "")]
    if so_df.empty:
        st.info("No sales orders found.")
    else:
        so_summary = (
            so_df.groupby(["marketplace", "sales_order"], dropna=False)
            .agg(
                revenue=("revenue", "sum"),
                units=("units", "sum"),
                orders=("order_id", "nunique")
            )
            .reset_index()
            .sort_values("revenue", ascending=False)
        )

        st.dataframe(
            so_summary,
            use_container_width=True,
            hide_index=True
        )