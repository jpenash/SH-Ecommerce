import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_amazon_settlements_import():

    st.subheader("Amazon Settlements Import")

    uploaded_file = st.file_uploader(
        "Upload Amazon Settlement Report",
        type=["csv", "xlsx"],
        key="amazon_settlements_uploader"
    )

    if uploaded_file is not None:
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

            # 🔥 Mapeo típico de Amazon settlement report
            column_map = {
                "settlement-id": "settlement_id",
                "settlement-start-date": "settlement_start_date",
                "settlement-end-date": "settlement_end_date",
                "posted-date": "posted_date",
                "order-id": "order_id",
                "sku": "sku",
                "amount-type": "amount_type",
                "amount-description": "amount_description",
                "amount": "amount"
            }

            df = df.rename(columns={k: v for k, v in column_map.items() if k in df.columns})

            st.write("### Mapped Columns")
            st.write(list(df.columns))

            required_columns = ["amount", "amount_type"]

            missing = [col for col in required_columns if col not in df.columns]

            if missing:
                st.error(f"Missing required columns: {missing}")
                return

            # valores por defecto
            for col in [
                "settlement_id",
                "settlement_start_date",
                "settlement_end_date",
                "posted_date",
                "order_id",
                "sku",
                "amount_description"
            ]:
                if col not in df.columns:
                    df[col] = None

            st.write("### Preview")
            st.dataframe(df.head(20), use_container_width=True)

            if st.button("Save Settlement Data"):

                inserted = 0
                errors = 0

                insert_query = text("""
                    INSERT INTO amazon_settlement_lines
                    (
                        settlement_id,
                        settlement_start_date,
                        settlement_end_date,
                        posted_date,
                        order_id,
                        sku,
                        amount_type,
                        amount_description,
                        amount
                    )
                    VALUES
                    (
                        :settlement_id,
                        :settlement_start_date,
                        :settlement_end_date,
                        :posted_date,
                        :order_id,
                        :sku,
                        :amount_type,
                        :amount_description,
                        :amount
                    )
                """)

                with engine.begin() as conn:
                    for _, row in df.iterrows():
                        try:
                            conn.execute(insert_query, {
                                "settlement_id": str(row["settlement_id"]) if pd.notna(row["settlement_id"]) else None,
                                "settlement_start_date": pd.to_datetime(row["settlement_start_date"]) if pd.notna(row["settlement_start_date"]) else None,
                                "settlement_end_date": pd.to_datetime(row["settlement_end_date"]) if pd.notna(row["settlement_end_date"]) else None,
                                "posted_date": pd.to_datetime(row["posted_date"]) if pd.notna(row["posted_date"]) else None,
                                "order_id": str(row["order_id"]) if pd.notna(row["order_id"]) else None,
                                "sku": str(row["sku"]) if pd.notna(row["sku"]) else None,
                                "amount_type": str(row["amount_type"]) if pd.notna(row["amount_type"]) else None,
                                "amount_description": str(row["amount_description"]) if pd.notna(row["amount_description"]) else None,
                                "amount": float(row["amount"]) if pd.notna(row["amount"]) else 0
                            })

                            inserted += 1

                        except Exception:
                            errors += 1

                st.success(f"Settlement import completed. Inserted: {inserted} | Errors: {errors}")

        except Exception as e:
            st.error(f"Error processing file: {e}")