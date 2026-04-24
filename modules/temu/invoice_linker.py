import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_temu_invoice_linker():
    st.subheader("Temu Invoice Linker")

    sales_orders_query = text("""
        SELECT DISTINCT sales_order
        FROM orders
        WHERE marketplace = 'Temu'
          AND sales_order IS NOT NULL
          AND TRIM(sales_order) <> ''
        ORDER BY sales_order
    """)

    with engine.connect() as conn:
        sales_orders_df = pd.read_sql(sales_orders_query, conn)

    if sales_orders_df.empty:
        st.warning("No Temu sales orders found.")
        return

    sales_order_options = sales_orders_df["sales_order"].dropna().tolist()

    selected_sales_order = st.selectbox(
        "Select Sales Order",
        sales_order_options
    )

    invoice_number = st.text_input(
        "Invoice Number",
        placeholder="Ej: INV-TEMU-0001"
    )

    preview_query = text("""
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
          AND sales_order = :sales_order
        ORDER BY date DESC, order_id
    """)

    with engine.connect() as conn:
        preview_df = pd.read_sql(
            preview_query,
            conn,
            params={"sales_order": selected_sales_order}
        )

    st.write("### Orders linked to selected Sales Order")
    st.dataframe(preview_df, use_container_width=True, hide_index=True)

    if not preview_df.empty:
        col1, col2, col3 = st.columns(3)
        col1.metric("Rows", len(preview_df))
        col2.metric("Units", int(pd.to_numeric(preview_df["units"], errors="coerce").fillna(0).sum()))
        col3.metric("Revenue", f"${pd.to_numeric(preview_df['revenue'], errors='coerce').fillna(0).sum():,.2f}")

    if st.button("Assign Invoice Number"):
        if not invoice_number.strip():
            st.error("Invoice Number is required.")
            return

        update_query = text("""
            UPDATE orders
            SET invoice_number = :invoice_number
            WHERE marketplace = 'Temu'
              AND sales_order = :sales_order
        """)

        count_query = text("""
            SELECT COUNT(*)
            FROM orders
            WHERE marketplace = 'Temu'
              AND sales_order = :sales_order
              AND invoice_number = :invoice_number
        """)

        with engine.begin() as conn:
            conn.execute(
                update_query,
                {
                    "invoice_number": invoice_number.strip(),
                    "sales_order": selected_sales_order
                }
            )

            updated_count = conn.execute(
                count_query,
                {
                    "sales_order": selected_sales_order,
                    "invoice_number": invoice_number.strip()
                }
            ).scalar()

        st.success(
            f"Invoice '{invoice_number.strip()}' assigned successfully to Sales Order '{selected_sales_order}'. "
            f"Rows updated: {updated_count}"
        )