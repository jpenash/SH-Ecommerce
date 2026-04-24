import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine
from io import BytesIO


def show_temu_accounting_export():
    st.subheader("Temu Accounting Export")

    batch_filter = st.text_input("Payment Batch Name (optional)")
    sales_order_filter = st.text_input("Sales Order (optional)")
    invoice_filter = st.text_input("Invoice Number (optional)")

    query = """
        SELECT
            payment_batch_name,
            payment_date,
            transaction_type,
            order_id,
            sku,
            product_details,
            total_product_charges,
            other_amount,
            total_amount,
            currency,
            sales_order,
            invoice_number,
            source_file_name
        FROM temu_payment_transactions
        WHERE 1=1
    """

    params = {}

    if batch_filter.strip():
        query += " AND payment_batch_name ILIKE :payment_batch_name"
        params["payment_batch_name"] = f"%{batch_filter.strip()}%"

    if sales_order_filter.strip():
        query += " AND sales_order ILIKE :sales_order"
        params["sales_order"] = f"%{sales_order_filter.strip()}%"

    if invoice_filter.strip():
        query += " AND invoice_number ILIKE :invoice_number"
        params["invoice_number"] = f"%{invoice_filter.strip()}%"

    query += " ORDER BY payment_date DESC, id DESC"

    with engine.connect() as conn:
        df = pd.read_sql(text(query), conn, params=params)

    if df.empty:
        st.warning("No Temu payment transactions found for export.")
        return

    df["payment_date"] = pd.to_datetime(df["payment_date"], errors="coerce")
    df["total_product_charges"] = pd.to_numeric(df["total_product_charges"], errors="coerce").fillna(0)
    df["other_amount"] = pd.to_numeric(df["other_amount"], errors="coerce").fillna(0)
    df["total_amount"] = pd.to_numeric(df["total_amount"], errors="coerce").fillna(0)

    tx_type_clean = df["transaction_type"].astype(str).str.strip().str.lower()

    payments_only = df[tx_type_clean == "order payment"].copy()
    refunds_reserve_other = df[tx_type_clean != "order payment"].copy()

    payments_with_links = payments_only.copy()
    payments_with_links = payments_with_links[
        [
            "payment_batch_name",
            "payment_date",
            "transaction_type",
            "order_id",
            "sku",
            "total_amount",
            "sales_order",
            "invoice_number",
            "currency",
            "source_file_name"
        ]
    ]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Rows", len(df))
    col2.metric("Payments", len(payments_only))
    col3.metric("Other Transactions", len(refunds_reserve_other))
    col4.metric("Total Amount", f"${df['total_amount'].sum():,.2f}")

    st.divider()

    st.write("### Preview - Payments With Sales Order / Invoice")
    preview_df = payments_with_links.copy()
    preview_df["payment_date"] = preview_df["payment_date"].dt.strftime("%Y-%m-%d")
    preview_df["total_amount"] = preview_df["total_amount"].round(2)
    st.dataframe(preview_df.head(50), use_container_width=True, hide_index=True)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        all_tx = df.copy()
        all_tx["payment_date"] = all_tx["payment_date"].dt.strftime("%Y-%m-%d")
        all_tx["total_product_charges"] = all_tx["total_product_charges"].round(2)
        all_tx["other_amount"] = all_tx["other_amount"].round(2)
        all_tx["total_amount"] = all_tx["total_amount"].round(2)
        all_tx.to_excel(writer, index=False, sheet_name="All Transactions")

        payments_sheet = payments_only.copy()
        payments_sheet["payment_date"] = payments_sheet["payment_date"].dt.strftime("%Y-%m-%d")
        payments_sheet["total_product_charges"] = payments_sheet["total_product_charges"].round(2)
        payments_sheet["other_amount"] = payments_sheet["other_amount"].round(2)
        payments_sheet["total_amount"] = payments_sheet["total_amount"].round(2)
        payments_sheet.to_excel(writer, index=False, sheet_name="Payments Only")

        other_sheet = refunds_reserve_other.copy()
        other_sheet["payment_date"] = other_sheet["payment_date"].dt.strftime("%Y-%m-%d")
        other_sheet["total_product_charges"] = other_sheet["total_product_charges"].round(2)
        other_sheet["other_amount"] = other_sheet["other_amount"].round(2)
        other_sheet["total_amount"] = other_sheet["total_amount"].round(2)
        other_sheet.to_excel(writer, index=False, sheet_name="Refunds_Reserve_Other")

        linked_sheet = payments_with_links.copy()
        linked_sheet["payment_date"] = linked_sheet["payment_date"].dt.strftime("%Y-%m-%d")
        linked_sheet["total_amount"] = linked_sheet["total_amount"].round(2)
        linked_sheet.to_excel(writer, index=False, sheet_name="Payments_With_SO_Invoice")

    output.seek(0)

    file_name = "temu_accounting_export.xlsx"
    if batch_filter.strip():
        safe_batch = batch_filter.strip().replace(" ", "_").replace("/", "-")
        file_name = f"temu_accounting_export_{safe_batch}.xlsx"

    st.download_button(
        label="Download Accounting Excel",
        data=output,
        file_name=file_name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )