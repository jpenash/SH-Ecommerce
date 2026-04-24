import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_temu_payments_viewer():
    st.subheader("Temu Payments Viewer")

    batch_filter = st.text_input("Search Payment Batch Name")
    tx_type_filter = st.text_input("Search Transaction Type")
    sales_order_filter = st.text_input("Search Sales Order")
    invoice_filter = st.text_input("Search Invoice Number")
    order_id_filter = st.text_input("Search Order ID")

    query = """
        SELECT *
        FROM temu_payment_transactions
        WHERE 1=1
    """

    params = {}

    if batch_filter.strip():
        query += " AND CAST(payment_batch_name AS TEXT) ILIKE :payment_batch_name"
        params["payment_batch_name"] = f"%{batch_filter.strip()}%"

    if tx_type_filter.strip():
        query += " AND CAST(transaction_type AS TEXT) ILIKE :transaction_type"
        params["transaction_type"] = f"%{tx_type_filter.strip()}%"

    if sales_order_filter.strip():
        query += " AND CAST(sales_order AS TEXT) ILIKE :sales_order"
        params["sales_order"] = f"%{sales_order_filter.strip()}%"

    if invoice_filter.strip():
        query += " AND CAST(invoice_number AS TEXT) ILIKE :invoice_number"
        params["invoice_number"] = f"%{invoice_filter.strip()}%"

    if order_id_filter.strip():
        query += " AND CAST(order_id AS TEXT) ILIKE :order_id"
        params["order_id"] = f"%{order_id_filter.strip()}%"

    query += " ORDER BY id DESC"

    with engine.connect() as conn:
        df = pd.read_sql(text(query), conn, params=params)

    if df.empty:
        st.warning("No Temu payment transactions found.")
        return

    st.write("### Available Columns")
    st.write(list(df.columns))

    # Conversión segura solo si existen las columnas
    if "payment_date" in df.columns:
        df["payment_date"] = pd.to_datetime(df["payment_date"], errors="coerce")

    for col in ["total_product_charges", "other_amount", "total_amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Métricas seguras
    col1, col2 = st.columns(2)
    col1.metric("Rows", len(df))

    if "total_amount" in df.columns:
        col2.metric("Total Amount", f"${df['total_amount'].sum():,.2f}")
    else:
        col2.metric("Total Amount", "N/A")

    st.divider()

    st.subheader("Transactions Detail")

    display_df = df.copy()

    if "payment_date" in display_df.columns:
        display_df["payment_date"] = pd.to_datetime(display_df["payment_date"], errors="coerce").dt.strftime("%Y-%m-%d")

    for col in ["total_product_charges", "other_amount", "total_amount"]:
        if col in display_df.columns:
            display_df[col] = pd.to_numeric(display_df[col], errors="coerce").round(2)

    st.dataframe(display_df, use_container_width=True, hide_index=True)