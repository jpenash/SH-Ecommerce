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


def show_amazon_financial_import():
    st.subheader("Amazon Financial Import")

    uploaded_file = st.file_uploader(
        "Upload Amazon Financial Report",
        type=["csv", "xlsx"],
        key="amazon_financial_uploader"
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
            "date": "transaction_date",
            "transaction status": "transaction_status",
            "transaction type": "transaction_type",
            "order id": "order_id",
            "product details": "product_details",
            "total product charges": "total_product_charges",
            "total promotional rebates": "total_promotional_rebates",
            "amazon fees": "amazon_fees",
            "other": "other_amount",
            "total (usd)": "total_amount",
            "total": "total_amount",
            "currency": "currency"
        }

        df = df.rename(columns={k: v for k, v in column_map.items() if k in df.columns})

        required_columns = [
            "transaction_date",
            "transaction_status",
            "transaction_type",
            "order_id",
            "product_details",
            "total_product_charges",
            "total_promotional_rebates",
            "amazon_fees",
            "other_amount",
            "total_amount"
        ]

        missing = [col for col in required_columns if col not in df.columns]
        if missing:
            st.error(f"Missing required columns: {missing}")
            return

        df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")
        df["total_product_charges"] = df["total_product_charges"].apply(clean_money)
        df["total_promotional_rebates"] = df["total_promotional_rebates"].apply(clean_money)
        df["amazon_fees"] = df["amazon_fees"].apply(clean_money)
        df["other_amount"] = df["other_amount"].apply(clean_money)
        df["total_amount"] = df["total_amount"].apply(clean_money)

        if "currency" not in df.columns:
            df["currency"] = "USD"

        df["source_report_type"] = "Amazon Financial Report"
        df["source_file_name"] = uploaded_file.name

        st.write("### Preview")
        st.dataframe(df.head(20), use_container_width=True)
        st.write(f"Rows detected: {len(df)}")

        if st.button("Save Amazon Financial Data", key="save_amazon_financial_data"):
            inserted = 0
            errors = 0

            delete_query = text("""
                DELETE FROM amazon_financial_transactions
                WHERE source_file_name = :source_file_name
            """)

            # Busca SKU más reciente por order_id en orders
            order_lookup_query = text("""
                SELECT sku
                FROM orders
                WHERE marketplace = 'Amazon'
                  AND order_id = :order_id
                ORDER BY date DESC, id DESC
                LIMIT 1
            """)

            insert_query = text("""
                INSERT INTO amazon_financial_transactions
                (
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
                )
                VALUES
                (
                    :transaction_date,
                    :transaction_status,
                    :transaction_type,
                    :order_id,
                    :sku,
                    :product_details,
                    :total_product_charges,
                    :total_promotional_rebates,
                    :amazon_fees,
                    :other_amount,
                    :total_amount,
                    :currency,
                    :source_report_type,
                    :source_file_name
                )
            """)

            with engine.begin() as conn:
                conn.execute(delete_query, {"source_file_name": uploaded_file.name})

                for _, row in df.iterrows():
                    try:
                        order_id = str(row["order_id"]).strip() if pd.notna(row["order_id"]) else ""
                        sku = None

                        if order_id:
                            linked_order = conn.execute(
                                order_lookup_query,
                                {"order_id": order_id}
                            ).fetchone()

                            if linked_order:
                                sku = linked_order[0]

                        conn.execute(
                            insert_query,
                            {
                                "transaction_date": row["transaction_date"] if pd.notna(row["transaction_date"]) else None,
                                "transaction_status": str(row["transaction_status"]).strip() if pd.notna(row["transaction_status"]) else None,
                                "transaction_type": str(row["transaction_type"]).strip() if pd.notna(row["transaction_type"]) else None,
                                "order_id": order_id if order_id else None,
                                "sku": sku,
                                "product_details": str(row["product_details"]).strip() if pd.notna(row["product_details"]) else None,
                                "total_product_charges": float(row["total_product_charges"]),
                                "total_promotional_rebates": float(row["total_promotional_rebates"]),
                                "amazon_fees": float(row["amazon_fees"]),
                                "other_amount": float(row["other_amount"]),
                                "total_amount": float(row["total_amount"]),
                                "currency": str(row["currency"]).strip() if pd.notna(row["currency"]) else "USD",
                                "source_report_type": "Amazon Financial Report",
                                "source_file_name": uploaded_file.name
                            }
                        )

                        inserted += 1

                    except Exception:
                        errors += 1

            st.success(f"Amazon financial import completed. Inserted: {inserted} | Errors: {errors}")

    except Exception as e:
        st.error(f"Error processing file: {e}")