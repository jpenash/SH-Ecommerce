import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_temu_orders_viewer():
    st.subheader("Temu Orders Viewer")

    sales_order_filter = st.text_input("Search Sales Order")
    invoice_filter = st.text_input("Search Invoice Number")
    order_id_filter = st.text_input("Search Order ID")
    sku_filter = st.text_input("Search SKU")

    query = """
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
        WHERE marketplace = 'Temu'
    """

    params = {}

    if sales_order_filter.strip():
        query += " AND sales_order ILIKE :sales_order"
        params["sales_order"] = f"%{sales_order_filter.strip()}%"

    if invoice_filter.strip():
        query += " AND invoice_number ILIKE :invoice_number"
        params["invoice_number"] = f"%{invoice_filter.strip()}%"

    if order_id_filter.strip():
        query += " AND order_id ILIKE :order_id"
        params["order_id"] = f"%{order_id_filter.strip()}%"

    if sku_filter.strip():
        query += " AND sku ILIKE :sku"
        params["sku"] = f"%{sku_filter.strip()}%"

    query += " ORDER BY date DESC, order_id DESC"

    with engine.connect() as conn:
        df = pd.read_sql(text(query), conn, params=params)

    if df.empty:
        st.warning("No Temu orders found.")
        return

    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Rows", len(df))
    col2.metric("Units", int(df["units"].sum()))
    col3.metric("Revenue", f"${df['revenue'].sum():,.2f}")
    col4.metric("Sales Orders", df["sales_order"].dropna().nunique())

    st.divider()

    display_df = df.copy()
    display_df["revenue"] = display_df["revenue"].round(2)

    if "date" in display_df.columns:
        display_df["date"] = pd.to_datetime(display_df["date"], errors="coerce").dt.strftime("%Y-%m-%d")

    st.dataframe(display_df, use_container_width=True, hide_index=True)