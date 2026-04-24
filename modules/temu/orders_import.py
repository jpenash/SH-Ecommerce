import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine
from modules.fifo_utils import run_fifo_after_import


def clean_money(value):
    if pd.isna(value):
        return 0.0
    value = str(value).replace("$", "").replace(",", "").strip()
    if value == "":
        return 0.0
    return float(value)


def show_temu_orders_import():
    st.subheader("Temu Orders Import")

    sales_order = st.text_input("Sales Order", placeholder="Ej: SO-TEMU-0001")

    uploaded_file = st.file_uploader(
        "Upload Temu Orders Report",
        type=["csv", "xlsx"],
        key="temu_orders_uploader"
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
            "purchase date": "date",
            "order id": "order_id",
            "contribution sku": "sku",
            "quantity purchased": "units",
            "goods base price": "revenue"
        }

        df_clean = df.rename(columns={k: v for k, v in column_map.items() if k in df.columns})

        required_columns = ["date", "order_id", "sku", "units", "revenue"]
        missing = [col for col in required_columns if col not in df_clean.columns]

        if missing:
            st.error(f"Missing required columns: {missing}")
            return

        df_clean["marketplace"] = "Temu"
        df_clean["sales_order"] = sales_order.strip() if sales_order else None
        df_clean["invoice_number"] = None

        df_clean["date"] = pd.to_datetime(df_clean["date"], errors="coerce")
        df_clean["units"] = pd.to_numeric(df_clean["units"], errors="coerce").fillna(0).astype(int)
        df_clean["revenue"] = df_clean["revenue"].apply(clean_money)

        # Mantener solo columnas estándar
        df_clean = df_clean[
            [
                "date",
                "marketplace",
                "order_id",
                "sku",
                "units",
                "revenue",
                "sales_order",
                "invoice_number"
            ]
        ]

        st.write("### Preview")
        st.dataframe(df_clean.head(20), use_container_width=True)

        st.write(f"Rows detected: {len(df_clean)}")

        if st.button("Save Temu Orders"):
            if not sales_order.strip():
                st.error("Sales Order is required.")
                return

            inserted = 0
            duplicates = 0
            errors = 0

            with engine.begin() as conn:
                for _, row in df_clean.iterrows():
                    try:
                        order_id = str(row["order_id"]).strip() if pd.notna(row["order_id"]) else ""
                        sku = str(row["sku"]).strip() if pd.notna(row["sku"]) else ""

                        if not order_id or not sku:
                            errors += 1
                            continue

                        existing = conn.execute(
                            text("""
                                SELECT 1
                                FROM orders
                                WHERE marketplace = :marketplace
                                  AND order_id = :order_id
                                  AND sku = :sku
                                LIMIT 1
                            """),
                            {
                                "marketplace": "Temu",
                                "order_id": order_id,
                                "sku": sku
                            }
                        ).fetchone()

                        if existing:
                            duplicates += 1
                            continue

                        conn.execute(
                            text("""
                                INSERT INTO orders
                                (
                                    date,
                                    marketplace,
                                    order_id,
                                    sku,
                                    units,
                                    revenue,
                                    sales_order,
                                    invoice_number
                                )
                                VALUES
                                (
                                    :date,
                                    :marketplace,
                                    :order_id,
                                    :sku,
                                    :units,
                                    :revenue,
                                    :sales_order,
                                    :invoice_number
                                )
                            """),
                            {
                                "date": row["date"] if pd.notna(row["date"]) else None,
                                "marketplace": "Temu",
                                "order_id": order_id,
                                "sku": sku,
                                "units": int(row["units"]) if pd.notna(row["units"]) else 0,
                                "revenue": float(row["revenue"]) if pd.notna(row["revenue"]) else 0,
                                "sales_order": row["sales_order"],
                                "invoice_number": None
                            }
                        )

                        inserted += 1

                    except Exception:
                        errors += 1

            st.success(
                f"Temu import completed. Inserted: {inserted} | Duplicates: {duplicates} | Errors: {errors}"
            )

    except Exception as e:
        st.error(f"Error processing file: {e}")