import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def clean_money(value):
    if pd.isna(value):
        return 0.0
    value = str(value).replace("$", "").replace(",", "").strip()
    if value == "":
        return 0.0
    try:
        return float(value)
    except Exception:
        return 0.0


def show_temu_payments_import():
    st.subheader("Temu Payments Import")

    payment_batch_name = st.text_input(
        "Payment Batch Name",
        placeholder="Ej: TEMU-PAY-2026-03-09"
    )

    uploaded_file = st.file_uploader(
        "Upload Temu Payments Report",
        type=["csv", "xlsx"],
        key="temu_payments_uploader"
    )

    if uploaded_file is None:
        return

    try:
        if uploaded_file.name.endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            df = pd.read_excel(uploaded_file)

        st.success("File uploaded successfully")

        st.write("### Original Columns")
        st.write(list(df.columns))

        df.columns = df.columns.str.strip().str.lower()

        st.write("### Cleaned Columns")
        st.write(list(df.columns))

        column_map = {
            "date": "payment_date",
            "transaction type": "transaction_type",
            "order id": "order_id",
            "product details": "product_details",
            "total product charges": "total_product_charges",
            "other": "other_amount",
            "total": "total_amount",
            "currency": "currency"
        }

        df = df.rename(columns={k: v for k, v in column_map.items() if k in df.columns})

        required_columns = [
            "payment_date",
            "transaction_type",
            "order_id",
            "product_details",
            "total_product_charges",
            "other_amount",
            "total_amount",
            "currency"
        ]

        missing = [col for col in required_columns if col not in df.columns]
        if missing:
            st.error(f"Missing required columns: {missing}")
            return

        df["payment_date"] = pd.to_datetime(df["payment_date"], errors="coerce")
        df["transaction_type"] = df["transaction_type"].astype(str).str.strip()
        df["order_id"] = df["order_id"].astype(str).str.strip()
        df["product_details"] = df["product_details"].astype(str).str.strip()
        df["total_product_charges"] = df["total_product_charges"].apply(clean_money)
        df["other_amount"] = df["other_amount"].apply(clean_money)
        df["total_amount"] = df["total_amount"].apply(clean_money)
        df["currency"] = df["currency"].astype(str).str.strip()

        df["payment_batch_name"] = payment_batch_name.strip() if payment_batch_name else None
        df["source_file_name"] = uploaded_file.name

        # Normalizar order_id vacío
        df["order_id"] = df["order_id"].replace({"nan": "", "None": "", "none": ""})

        st.write("### Preview")
        st.dataframe(df.head(20), use_container_width=True)
        st.write(f"Rows detected: {len(df)}")

        if st.button("Save Temu Payments", key="save_temu_payments"):
            if not payment_batch_name.strip():
                st.error("Payment Batch Name is required.")
                return

            try:
                with engine.connect() as conn:
                    orders_lookup = pd.read_sql(
                        text("""
                            SELECT
                                order_id,
                                sku,
                                sales_order,
                                invoice_number,
                                date
                            FROM orders
                            WHERE marketplace = 'Temu'
                        """),
                        conn
                    )

                if orders_lookup.empty:
                    orders_lookup = pd.DataFrame(
                        columns=["order_id", "sku", "sales_order", "invoice_number", "date"]
                    )

                # Si hay varias filas por order_id en orders, nos quedamos con la más reciente
                if not orders_lookup.empty:
                    orders_lookup["date"] = pd.to_datetime(orders_lookup["date"], errors="coerce")
                    orders_lookup = (
                        orders_lookup
                        .sort_values(["order_id", "date"], ascending=[True, False])
                        .drop_duplicates(subset=["order_id"], keep="first")
                    )

                # Enriquecer solo por order_id
                df_enriched = df.merge(
                    orders_lookup[["order_id", "sku", "sales_order", "invoice_number"]],
                    on="order_id",
                    how="left"
                )

                # Solo queremos pegar SO/invoice automáticamente a Order Payment
                non_payment_mask = df_enriched["transaction_type"].str.lower() != "order payment"
                df_enriched.loc[non_payment_mask, ["sku", "sales_order", "invoice_number"]] = None

                # Columnas finales en el orden correcto
                final_df = df_enriched[
                    [
                        "payment_batch_name",
                        "payment_date",
                        "transaction_type",
                        "order_id",
                        "sku",
                        "product_details",
                        "total_product_charges",
                        "other_amount",
                        "total_amount",
                        "currency",
                        "sales_order",
                        "invoice_number",
                        "source_file_name"
                    ]
                ].copy()

                # Convertir NaT/NaN a None para Postgres
                final_df = final_df.where(pd.notnull(final_df), None)

                with engine.begin() as conn:
                    # Evita duplicar si subes el mismo archivo otra vez
                    conn.execute(
                        text("""
                            DELETE FROM temu_payment_transactions
                            WHERE source_file_name = :source_file_name
                        """),
                        {"source_file_name": uploaded_file.name}
                    )

                    final_df.to_sql(
                        "temu_payment_transactions",
                        conn,
                        if_exists="append",
                        index=False,
                        method="multi"
                    )

                with engine.connect() as conn:
                    total_saved = conn.execute(
                        text("""
                            SELECT COUNT(*)
                            FROM temu_payment_transactions
                            WHERE source_file_name = :source_file_name
                        """),
                        {"source_file_name": uploaded_file.name}
                    ).scalar()

                linked_payments = final_df[
                    (final_df["transaction_type"].astype(str).str.lower() == "order payment") &
                    (final_df["sales_order"].notna())
                ]

                st.success(f"Temu payments import completed. Inserted: {len(final_df)}")
                st.info(f"Rows currently stored for this file: {total_saved}")
                st.info(f"Order Payment rows linked to Sales Order / Invoice: {len(linked_payments)}")

                st.write("### Saved Preview")
                st.dataframe(final_df.head(20), use_container_width=True)

            except Exception as e:
                st.error(f"Database save error: {e}")

    except Exception as e:
        st.error(f"Error processing file: {e}")