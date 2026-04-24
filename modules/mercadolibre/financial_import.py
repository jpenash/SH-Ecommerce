import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine
import datetime


def clean_money(value):
    if pd.isna(value):
        return 0.0

    value = str(value).strip()

    if value == "":
        return 0.0

    value = (
        value.replace("$", "")
        .replace("usd", "")
        .replace("USD", "")
        .replace(",", "")
        .strip()
    )

    try:
        return float(value)
    except:
        return 0.0


def normalize_columns(df):
    df.columns = (
        df.columns.astype(str)
        .str.strip()
        .str.lower()
        .str.replace("\n", " ", regex=False)
    )
    return df


def auto_detect_column(df, keywords):
    for col in df.columns:
        col_clean = str(col).lower()
        if any(k in col_clean for k in keywords):
            return col
    return None


def clean_text(value):
    if pd.isna(value):
        return None
    value = str(value).strip()
    return None if value == "" or value.lower() == "nan" else value


def show_mercadolibre_financial_import():
    st.subheader("Mercado Libre Financial Import")

    uploaded_file = st.file_uploader(
        "Upload Mercado Libre Payment Report",
        type=["xlsx", "csv"]
    )

    if uploaded_file is None:
        return

    # Batch automático
    today = datetime.datetime.today().strftime('%Y-%m-%d')
    batch_name = f"ML-FIN-{today}-{uploaded_file.name}"

    st.info(f"Batch Name: {batch_name}")

    try:
        # ---------------- LOAD FILE ----------------
        if uploaded_file.name.endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            df = pd.read_excel(uploaded_file)

        df = normalize_columns(df)

        st.write("Columns detected:")
        st.write(list(df.columns))

        # ---------------- DETECT COLUMNS ----------------
        if "amount" not in df.columns:
            col = auto_detect_column(df, ["amount", "total", "monto", "importe", "net"])
            if col:
                df = df.rename(columns={col: "amount"})
            else:
                st.error("No amount column detected")
                return

        if "transaction_date" not in df.columns:
            col = auto_detect_column(df, ["date", "fecha"])
            if col:
                df = df.rename(columns={col: "transaction_date"})
            else:
                st.error("No date column detected")
                return

        # ---------------- CLEAN ----------------
        df["amount"] = df["amount"].apply(clean_money)
        df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")

        df = df[df["transaction_date"].notna()]

        if df.empty:
            st.error("No valid data")
            return

        # columnas opcionales
        for col in ["transaction_type", "order_id", "pack_id", "description", "currency"]:
            if col not in df.columns:
                df[col] = None

        df["transaction_type"] = df["transaction_type"].apply(clean_text)
        df["order_id"] = df["order_id"].apply(clean_text)
        df["pack_id"] = df["pack_id"].apply(clean_text)
        df["description"] = df["description"].apply(clean_text)
        df["currency"] = df["currency"].apply(clean_text).fillna("USD")

        st.dataframe(df.head(20), use_container_width=True)

        # ---------------- SAVE ----------------
        if st.button("Save Financial Data"):

            delete_query = text("""
                DELETE FROM mercadolibre_financial_transactions
                WHERE source_file_name = :file
            """)

            insert_query = text("""
                INSERT INTO mercadolibre_financial_transactions
                (
                    payment_batch_name,
                    transaction_date,
                    transaction_type,
                    order_id,
                    pack_id,
                    description,
                    amount,
                    currency,
                    source_file_name
                )
                VALUES
                (
                    :payment_batch_name,
                    :transaction_date,
                    :transaction_type,
                    :order_id,
                    :pack_id,
                    :description,
                    :amount,
                    :currency,
                    :source_file_name
                )
                ON CONFLICT DO NOTHING
            """)

            inserted = 0

            with engine.begin() as conn:
                conn.execute(delete_query, {"file": uploaded_file.name})

                for _, row in df.iterrows():
                    conn.execute(
                        insert_query,
                        {
                            "payment_batch_name": batch_name,
                            "transaction_date": row["transaction_date"],
                            "transaction_type": row["transaction_type"],
                            "order_id": row["order_id"],
                            "pack_id": row["pack_id"],
                            "description": row["description"],
                            "amount": float(row["amount"]),
                            "currency": row["currency"],
                            "source_file_name": uploaded_file.name
                        }
                    )
                    inserted += 1

            st.success(f"Import completed: {inserted} rows processed")

    except Exception as e:
        st.error(f"Error: {e}")