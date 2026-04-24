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


def show_mercadolibre_inventory_import():
    st.subheader("Mercado Libre Inventory Import")

    st.markdown("### Shipment Information")

    col1, col2, col3 = st.columns(3)

    with col1:
        invoice_number = st.text_input("Invoice Number")

    with col2:
        sent_date = st.date_input("Invoice / Shipment Date")

    with col3:
        receipt_status = st.selectbox(
            "Receipt Status",
            ["Received", "Not Received"]
        )

    uploaded_file = st.file_uploader(
        "Upload Sales Order / Inventory File",
        type=["xlsx", "csv"],
        key="ml_inventory_uploader"
    )

    if uploaded_file is None:
        return

    try:
        # -------------------------
        # LEER ARCHIVO
        # -------------------------
        if uploaded_file.name.lower().endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            df = pd.read_excel(uploaded_file)

        if df.empty:
            st.warning("The uploaded file is empty.")
            return

        st.success("File uploaded successfully")

        st.write("### Original Columns")
        st.write(list(df.columns))

        # -------------------------
        # LIMPIEZA DE COLUMNAS
        # -------------------------
        df.columns = (
            df.columns.astype(str)
            .str.strip()
            .str.lower()
        )

        st.write("### Cleaned Columns")
        st.write(list(df.columns))

        # -------------------------
        # MAPEO FLEXIBLE
        # -------------------------
        column_map = {
            # SKU
            "sku": "sku",
            "item number": "sku",
            "product code": "sku",
            "no.": "sku",
            "no": "sku",
            "item no.": "sku",
            "item no": "sku",

            # Quantity
            "quantity": "quantity",
            "qty": "quantity",

            # Cost per unit
            "cost": "cost_per_unit",
            "unit cost": "cost_per_unit",
            "cost per unit": "cost_per_unit",
            "unit price excl. tax": "cost_per_unit",
            "net price": "cost_per_unit",

            # Description
            "description": "description",
            "product": "description",
            "item name": "description"
        }

        rename_dict = {}
        for col in df.columns:
            if col in column_map:
                rename_dict[col] = column_map[col]

        df = df.rename(columns=rename_dict)

        # Si hay columnas duplicadas tras renombrar, quedarse con la primera
        df = df.loc[:, ~df.columns.duplicated()]

        # -------------------------
        # VALIDAR COLUMNAS REQUERIDAS
        # -------------------------
        required = ["sku", "quantity", "cost_per_unit"]
        missing = [c for c in required if c not in df.columns]

        if missing:
            st.error(f"Missing required columns: {missing}")
            return

        # -------------------------
        # VALIDAR DATOS DEL LOTE
        # -------------------------
        if not invoice_number.strip():
            st.warning("Please enter the Invoice Number before saving.")
        if receipt_status not in ["Received", "Not Received"]:
            st.warning("Please select a valid Receipt Status.")

        # -------------------------
        # LIMPIAR DATOS
        # -------------------------
        df["sku"] = df["sku"].astype(str).str.strip()
        df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0)
        df["cost_per_unit"] = df["cost_per_unit"].apply(clean_money)

        if "description" not in df.columns:
            df["description"] = None
        else:
            df["description"] = df["description"].astype(str).replace("nan", "").str.strip()

        # quitar filas inválidas
        df = df[df["sku"].notna()].copy()
        df = df[df["sku"] != ""].copy()
        df = df[df["sku"].str.lower() != "nan"].copy()

        # quitar filas con cantidad <= 0
        df = df[df["quantity"] > 0].copy()

        if df.empty:
            st.warning("No valid rows found after cleaning.")
            return

        # convertir quantity a entero
        df["quantity"] = df["quantity"].astype(int)

        # Si no está recibido, no debe entrar al inventario disponible
        if receipt_status == "Received":
            df["remaining_quantity_to_save"] = df["quantity"]
        else:
            df["remaining_quantity_to_save"] = 0

        st.markdown("### Import Summary")
        s1, s2, s3 = st.columns(3)
        s1.metric("Rows", len(df))
        s2.metric("Invoice", invoice_number if invoice_number.strip() else "Missing")
        s3.metric("Status", receipt_status)

        st.write("### Preview")
        preview_df = df.copy()
        preview_df["invoice_number"] = invoice_number
        preview_df["receipt_status"] = receipt_status
        preview_df["sent_date"] = pd.to_datetime(sent_date).strftime("%Y-%m-%d")
        preview_df["remaining_quantity_to_save"] = preview_df["remaining_quantity_to_save"]

        st.dataframe(
            preview_df[
                [
                    "sku",
                    "quantity",
                    "cost_per_unit",
                    "description",
                    "invoice_number",
                    "receipt_status",
                    "sent_date",
                    "remaining_quantity_to_save"
                ]
            ].head(20),
            use_container_width=True
        )

        # -------------------------
        # GUARDAR
        # -------------------------
        if st.button("Save Inventory", key="save_ml_inventory"):
            if not invoice_number.strip():
                st.error("Invoice Number is required.")
                return

            inserted = 0
            errors = 0

            query = text("""
                INSERT INTO inventory_receipts
                (
                    sku,
                    quantity,
                    remaining_quantity,
                    cost_per_unit,
                    description,
                    marketplace,
                    received_date,
                    invoice_number,
                    receipt_status,
                    sent_date
                )
                VALUES
                (
                    :sku,
                    :quantity,
                    :remaining_quantity,
                    :cost_per_unit,
                    :description,
                    :marketplace,
                    NOW(),
                    :invoice_number,
                    :receipt_status,
                    :sent_date
                )
            """)

            with engine.begin() as conn:
                for _, row in df.iterrows():
                    try:
                        sku = str(row["sku"]).strip()
                        quantity = int(row["quantity"])
                        cost_per_unit = float(row["cost_per_unit"])
                        remaining_quantity = int(row["remaining_quantity_to_save"])

                        description = None
                        if pd.notna(row["description"]):
                            description = str(row["description"]).strip()
                            if description == "":
                                description = None

                        if sku == "":
                            errors += 1
                            continue

                        conn.execute(
                            query,
                            {
                                "sku": sku,
                                "quantity": quantity,
                                "remaining_quantity": remaining_quantity,
                                "cost_per_unit": cost_per_unit,
                                "description": description,
                                "marketplace": "Mercado Libre",
                                "invoice_number": invoice_number.strip(),
                                "receipt_status": receipt_status,
                                "sent_date": pd.to_datetime(sent_date)
                            }
                        )

                        inserted += 1

                    except Exception as row_error:
                        errors += 1
                        st.warning(f"Error in row with SKU {row.get('sku', 'UNKNOWN')}: {row_error}")

            st.success(f"Inventory imported. Inserted: {inserted} | Errors: {errors}")

            if receipt_status == "Not Received":
                st.info("These units were saved as sent but not yet available in inventory.")
            else:
                st.info("These units are now counted as available inventory.")

    except Exception as e:
        st.error(f"Error processing file: {e}")