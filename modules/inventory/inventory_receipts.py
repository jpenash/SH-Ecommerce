import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


MARKETPLACE_OPTIONS = ["Amazon", "Mercado Libre", "eBay", "Temu", "Walmart", "Other"]
RECEIPT_STATUS_OPTIONS = ["Received", "In Transit", "Not Received", "Cancelled"]


def normalize_text(value):
    if pd.isna(value):
        return None
    value = str(value).strip()
    return value if value else None


def normalize_receipt_status(value):
    if pd.isna(value):
        return "Received"

    value_clean = str(value).strip().lower()

    status_map = {
        "received": "Received",
        "in transit": "In Transit",
        "in_transit": "In Transit",
        "transit": "In Transit",
        "pending": "In Transit",
        "not received": "Not Received",
        "not_received": "Not Received",
        "notreceived": "Not Received",
        "cancelled": "Cancelled",
        "canceled": "Cancelled"
    }

    return status_map.get(value_clean, "Received")


def calculate_remaining_quantity(quantity, receipt_status):
    if receipt_status == "Received":
        return int(quantity)
    return 0


def safe_parse_datetime(value):
    if pd.isna(value) or value is None or str(value).strip() == "":
        return None
    try:
        return pd.to_datetime(value)
    except Exception:
        return None


def show_inventory_receipts():
    st.subheader("Inventory Receipts")

    tab1, tab2 = st.tabs(["Add Inventory", "Bulk Upload"])

    # =========================================================
    # TAB 1 - ADD INVENTORY
    # =========================================================
    with tab1:
        st.markdown("### Add Inventory")

        col1, col2, col3 = st.columns(3)

        with col1:
            sku = st.text_input("SKU")
            quantity = st.number_input("Quantity", min_value=1, step=1)
            cost = st.number_input("Cost per unit", min_value=0.0, step=0.01)
            marketplace = st.selectbox(
                "Marketplace",
                MARKETPLACE_OPTIONS,
                index=0
            )

        with col2:
            supplier = st.text_input("Supplier")
            invoice_number = st.text_input("Invoice Number")
            description = st.text_input("Description")
            notes = st.text_input("Notes")

        with col3:
            receipt_status = st.selectbox(
                "Receipt Status",
                RECEIPT_STATUS_OPTIONS,
                index=0
            )
            received_date = st.date_input("Received Date")
            sent_date = st.date_input("Sent Date")
            not_received_reason = st.text_input("Reason if not received / cancelled")

        if st.button("Add Inventory"):
            sku_clean = normalize_text(sku)
            supplier_clean = normalize_text(supplier)
            invoice_number_clean = normalize_text(invoice_number)
            description_clean = normalize_text(description)
            notes_clean = normalize_text(notes)
            not_received_reason_clean = normalize_text(not_received_reason)

            if not sku_clean:
                st.warning("SKU is required.")
            elif quantity <= 0:
                st.warning("Quantity must be greater than 0.")
            elif cost < 0:
                st.warning("Cost per unit cannot be negative.")
            elif receipt_status in ["Not Received", "Cancelled"] and not not_received_reason_clean:
                st.warning("Please provide a reason when status is Not Received or Cancelled.")
            else:
                remaining_quantity = calculate_remaining_quantity(quantity, receipt_status)

                insert_query = text("""
                    INSERT INTO inventory_receipts
                    (
                        sku,
                        quantity,
                        remaining_quantity,
                        cost_per_unit,
                        supplier,
                        notes,
                        received_date,
                        sent_date,
                        marketplace,
                        invoice_number,
                        description,
                        receipt_status,
                        not_received_reason
                    )
                    VALUES
                    (
                        :sku,
                        :quantity,
                        :remaining_quantity,
                        :cost_per_unit,
                        :supplier,
                        :notes,
                        :received_date,
                        :sent_date,
                        :marketplace,
                        :invoice_number,
                        :description,
                        :receipt_status,
                        :not_received_reason
                    )
                """)

                params = {
                    "sku": sku_clean,
                    "quantity": int(quantity),
                    "remaining_quantity": int(remaining_quantity),
                    "cost_per_unit": float(cost),
                    "supplier": supplier_clean,
                    "notes": notes_clean,
                    "received_date": pd.to_datetime(received_date) if received_date else None,
                    "sent_date": pd.to_datetime(sent_date) if sent_date else None,
                    "marketplace": marketplace.strip(),
                    "invoice_number": invoice_number_clean,
                    "description": description_clean,
                    "receipt_status": receipt_status,
                    "not_received_reason": not_received_reason_clean
                }

                with engine.begin() as conn:
                    conn.execute(insert_query, params)

                st.success(
                    f"Inventory added successfully for {marketplace}. "
                    f"Remaining quantity set to {remaining_quantity}."
                )

    # =========================================================
    # TAB 2 - BULK UPLOAD
    # =========================================================
    with tab2:
        st.markdown("### Bulk Upload Inventory")
        st.markdown(
            """
            Upload an Excel or CSV.

            Accepted formats:
            - Internal format: `sku`, `quantity`, `cost_per_unit`
            - Extended format: can also include
              `received_date`, `sent_date`, `receipt_status`, `not_received_reason`,
              `supplier`, `invoice_number`, `description`, `marketplace`, `notes`
            - Amazon format: `No.`, `Quantity`, `Unit Price Excl. Tax`
            """
        )

        default_marketplace = st.selectbox(
            "Default marketplace for rows that don't have marketplace",
            MARKETPLACE_OPTIONS,
            index=0,
            key="bulk_default_marketplace"
        )

        default_receipt_status = st.selectbox(
            "Default receipt status for rows that don't have receipt_status",
            RECEIPT_STATUS_OPTIONS,
            index=0,
            key="bulk_default_receipt_status"
        )

        uploaded_file = st.file_uploader(
            "Upload inventory file",
            type=["csv", "xlsx"],
            key="inventory_bulk_uploader"
        )

        if uploaded_file is not None:
            try:
                if uploaded_file.name.endswith(".csv"):
                    df = pd.read_csv(uploaded_file)
                else:
                    df = pd.read_excel(uploaded_file)

                st.write("### Original Columns")
                st.write(list(df.columns))

                df.columns = df.columns.str.strip()

                # -------------------------------------------------
                # AUTO MAP COMMON MARKETPLACE COLUMNS TO INTERNAL ONES
                # -------------------------------------------------
                rename_map = {}

                for col in df.columns:
                    col_clean = str(col).strip().lower()

                    if col_clean in ["sku"]:
                        rename_map[col] = "sku"
                    elif col_clean in ["quantity", "qty"]:
                        rename_map[col] = "quantity"
                    elif col_clean in ["cost_per_unit", "cost per unit"]:
                        rename_map[col] = "cost_per_unit"
                    elif col_clean in ["received_date", "received date", "receipt date"]:
                        rename_map[col] = "received_date"
                    elif col_clean in ["sent_date", "sent date", "ship date", "shipment date"]:
                        rename_map[col] = "sent_date"
                    elif col_clean in ["receipt_status", "receipt status", "status"]:
                        rename_map[col] = "receipt_status"
                    elif col_clean in ["not_received_reason", "not received reason", "reason", "cancel_reason"]:
                        rename_map[col] = "not_received_reason"
                    elif col_clean in ["supplier", "vendor"]:
                        rename_map[col] = "supplier"
                    elif col_clean in ["invoice_number", "invoice number", "invoice", "po number", "po no", "temu po. number"]:
                        rename_map[col] = "invoice_number"
                    elif col_clean in ["description", "product description"]:
                        rename_map[col] = "description"
                    elif col_clean in ["notes", "tracking number"]:
                        rename_map[col] = "notes"
                    elif col_clean in ["marketplace", "channel"]:
                        rename_map[col] = "marketplace"

                    # Amazon / supplier formats
                    elif col_clean in ["no.", "no", "item no", "item no.", "model code"]:
                        if "sku" not in rename_map.values():
                            rename_map[col] = "sku"
                    elif col_clean in ["unit price excl. tax", "unit price", "unit cost", "price"]:
                        if "cost_per_unit" not in rename_map.values():
                            rename_map[col] = "cost_per_unit"

                df = df.rename(columns=rename_map)
                df.columns = [str(col).strip().lower().replace(" ", "_") for col in df.columns]

                st.write("### Mapped / Cleaned Columns")
                st.write(list(df.columns))

                required_columns = ["sku", "quantity", "cost_per_unit"]
                missing_columns = [col for col in required_columns if col not in df.columns]

                if missing_columns:
                    st.error(f"Missing required columns after mapping: {missing_columns}")
                    st.info(
                        "For Amazon files, the system expects to map:\n"
                        "- No. -> sku\n"
                        "- Quantity -> quantity\n"
                        "- Unit Price Excl. Tax -> cost_per_unit"
                    )
                else:
                    optional_defaults = {
                        "supplier": None,
                        "notes": None,
                        "received_date": None,
                        "sent_date": None,
                        "marketplace": default_marketplace,
                        "invoice_number": None,
                        "description": None,
                        "receipt_status": default_receipt_status,
                        "not_received_reason": None
                    }

                    for col, default_value in optional_defaults.items():
                        if col not in df.columns:
                            df[col] = default_value

                    # keep only item/product rows if file has Type column
                    if "type" in df.columns:
                        df["type"] = df["type"].astype(str).str.strip().str.lower()
                        df = df[df["type"] == "item"].copy()

                    # -------------------------
                    # CLEAN VALUES
                    # -------------------------
                    df["sku"] = df["sku"].astype(str).str.strip()
                    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
                    df["cost_per_unit"] = pd.to_numeric(df["cost_per_unit"], errors="coerce")

                    df["marketplace"] = df["marketplace"].astype(str).str.strip()
                    df.loc[
                        df["marketplace"].isna() |
                        (df["marketplace"] == "") |
                        (df["marketplace"].str.lower() == "nan"),
                        "marketplace"
                    ] = default_marketplace

                    df["receipt_status"] = df["receipt_status"].apply(normalize_receipt_status)

                    df["supplier"] = df["supplier"].apply(normalize_text)
                    df["notes"] = df["notes"].apply(normalize_text)
                    df["invoice_number"] = df["invoice_number"].apply(normalize_text)
                    df["description"] = df["description"].apply(normalize_text)
                    df["not_received_reason"] = df["not_received_reason"].apply(normalize_text)

                    df["received_date"] = df["received_date"].apply(safe_parse_datetime)
                    df["sent_date"] = df["sent_date"].apply(safe_parse_datetime)

                    df["remaining_quantity"] = df.apply(
                        lambda row: calculate_remaining_quantity(row["quantity"], row["receipt_status"])
                        if pd.notna(row["quantity"]) else 0,
                        axis=1
                    )

                    st.write("### Preview")
                    preview_cols = [
                        "sku",
                        "quantity",
                        "remaining_quantity",
                        "cost_per_unit",
                        "marketplace",
                        "receipt_status",
                        "received_date",
                        "sent_date",
                        "invoice_number",
                        "description",
                        "not_received_reason"
                    ]

                    preview_cols = [col for col in preview_cols if col in df.columns]

                    st.dataframe(
                        df[preview_cols].head(20),
                        use_container_width=True
                    )

                    if st.button("Save Bulk Inventory"):
                        inserted_count = 0
                        error_count = 0

                        insert_query = text("""
                            INSERT INTO inventory_receipts
                            (
                                sku,
                                quantity,
                                remaining_quantity,
                                cost_per_unit,
                                supplier,
                                notes,
                                received_date,
                                sent_date,
                                marketplace,
                                invoice_number,
                                description,
                                receipt_status,
                                not_received_reason
                            )
                            VALUES
                            (
                                :sku,
                                :quantity,
                                :remaining_quantity,
                                :cost_per_unit,
                                :supplier,
                                :notes,
                                :received_date,
                                :sent_date,
                                :marketplace,
                                :invoice_number,
                                :description,
                                :receipt_status,
                                :not_received_reason
                            )
                        """)

                        with engine.begin() as conn:
                            for _, row in df.iterrows():
                                try:
                                    sku_value = normalize_text(row["sku"])
                                    quantity_value = row["quantity"]
                                    cost_value = row["cost_per_unit"]
                                    receipt_status_value = normalize_receipt_status(row["receipt_status"])
                                    reason_value = normalize_text(row["not_received_reason"])

                                    if not sku_value:
                                        error_count += 1
                                        continue

                                    if pd.isna(quantity_value) or float(quantity_value) <= 0:
                                        error_count += 1
                                        continue

                                    if pd.isna(cost_value) or float(cost_value) < 0:
                                        error_count += 1
                                        continue

                                    if receipt_status_value in ["Not Received", "Cancelled"] and not reason_value:
                                        error_count += 1
                                        continue

                                    quantity_int = int(float(quantity_value))
                                    remaining_quantity = calculate_remaining_quantity(quantity_int, receipt_status_value)

                                    params = {
                                        "sku": sku_value,
                                        "quantity": quantity_int,
                                        "remaining_quantity": int(remaining_quantity),
                                        "cost_per_unit": float(cost_value),
                                        "supplier": normalize_text(row["supplier"]),
                                        "notes": normalize_text(row["notes"]),
                                        "received_date": safe_parse_datetime(row["received_date"]),
                                        "sent_date": safe_parse_datetime(row["sent_date"]),
                                        "marketplace": normalize_text(row["marketplace"]) or default_marketplace,
                                        "invoice_number": normalize_text(row["invoice_number"]),
                                        "description": normalize_text(row["description"]),
                                        "receipt_status": receipt_status_value,
                                        "not_received_reason": reason_value
                                    }

                                    conn.execute(insert_query, params)
                                    inserted_count += 1

                                except Exception:
                                    error_count += 1

                        st.success(
                            f"Bulk upload completed. Inserted: {inserted_count} | Errors: {error_count}"
                        )

            except Exception as e:
                st.error(f"Error processing file: {e}")

    st.divider()

    # =========================================================
    # HISTORY
    # =========================================================
    st.subheader("Inventory Receipts History")

    history_marketplace = st.selectbox(
        "Filter history by marketplace",
        ["All"] + MARKETPLACE_OPTIONS,
        index=0,
        key="history_marketplace_filter"
    )

    if history_marketplace == "All":
        history_query = """
            SELECT
                sku,
                quantity,
                remaining_quantity,
                cost_per_unit,
                supplier,
                marketplace,
                invoice_number,
                description,
                receipt_status,
                not_received_reason,
                sent_date,
                received_date
            FROM inventory_receipts
            ORDER BY received_date DESC NULLS LAST, sent_date DESC NULLS LAST
        """
        df_history = pd.read_sql(history_query, engine)
    else:
        history_query = text("""
            SELECT
                sku,
                quantity,
                remaining_quantity,
                cost_per_unit,
                supplier,
                marketplace,
                invoice_number,
                description,
                receipt_status,
                not_received_reason,
                sent_date,
                received_date
            FROM inventory_receipts
            WHERE marketplace = :marketplace
            ORDER BY received_date DESC NULLS LAST, sent_date DESC NULLS LAST
        """)
        df_history = pd.read_sql(
            history_query,
            engine,
            params={"marketplace": history_marketplace}
        )

    if not df_history.empty:
        if "sent_date" in df_history.columns:
            df_history["sent_date"] = pd.to_datetime(df_history["sent_date"], errors="coerce")
        if "received_date" in df_history.columns:
            df_history["received_date"] = pd.to_datetime(df_history["received_date"], errors="coerce")

    st.dataframe(df_history, use_container_width=True, hide_index=True)