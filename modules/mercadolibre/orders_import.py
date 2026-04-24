import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine
from modules.inventory.fifo_profit import run_fifo_allocation_core


def clean_money(value):
    if pd.isna(value):
        return 0.0

    if isinstance(value, (int, float)):
        return float(value)

    value = str(value).strip()

    if value in ["", "-", "nan", "None", "none", "null"]:
        return 0.0

    value = (
        value.replace("$", "")
        .replace("US$", "")
        .replace("USD", "")
        .replace(",", "")
        .strip()
    )

    try:
        return float(value)
    except Exception:
        return 0.0


def safe_int(value):
    try:
        if pd.isna(value):
            return 0
        return int(float(value))
    except Exception:
        return 0


def normalize_column(col_name):
    col = str(col_name).strip().lower()
    col = col.replace("\n", " ")
    col = col.replace("\r", " ")
    col = col.replace("\t", " ")
    col = col.replace("#", " number ")
    col = col.replace("(", " ")
    col = col.replace(")", " ")
    col = col.replace(".", " ")
    col = col.replace(":", " ")
    col = col.replace("'", "")
    col = col.replace('"', "")
    col = " ".join(col.split())
    return col


def clean_text(value):
    if pd.isna(value):
        return None

    value = str(value).strip()

    if value == "" or value.lower() in ["nan", "none", "-", "null"]:
        return None

    return value


def find_header_row(raw_df):
    expected_headers = {
        "pack number",
        "order number",
        "order date",
        "country",
        "status",
        "shipment status",
        "units",
        "income per products usd",
        "total usd",
        "sku",
        "month of your fees billing",
    }

    max_scan = min(40, len(raw_df))

    for i in range(max_scan):
        row_values = [
            normalize_column(v)
            for v in raw_df.iloc[i].tolist()
            if pd.notna(v)
        ]
        row_set = set(row_values)

        matches = len(row_set.intersection(expected_headers))
        if matches >= 5:
            return i

    return None


def _read_excel_first_valid_sheet(uploaded_file):
    xls = pd.ExcelFile(uploaded_file)
    available_sheets = xls.sheet_names

    preferred_names = [
        "Orders US",
        "orders us",
        "Orders",
        "orders",
    ]

    for sheet in preferred_names:
        if sheet in available_sheets:
            return pd.read_excel(uploaded_file, sheet_name=sheet, header=None), sheet

    for sheet in available_sheets:
        raw_df = pd.read_excel(uploaded_file, sheet_name=sheet, header=None)
        header_row = find_header_row(raw_df)
        if header_row is not None:
            return raw_df, sheet

    return pd.read_excel(uploaded_file, sheet_name=available_sheets[0], header=None), available_sheets[0]


def load_mercadolibre_file(uploaded_file):
    filename = uploaded_file.name.lower()

    if filename.endswith(".csv"):
        df = pd.read_csv(uploaded_file)
        df.columns = [normalize_column(c) for c in df.columns]
        df = df.replace(r"^\s*$", pd.NA, regex=True)
        df = df.dropna(how="all").reset_index(drop=True)
        return df

    raw_df, detected_sheet = _read_excel_first_valid_sheet(uploaded_file)

    header_row = find_header_row(raw_df)
    if header_row is None:
        raise ValueError(
            f"Could not detect the header row in sheet '{detected_sheet}'."
        )

    headers = raw_df.iloc[header_row].tolist()
    headers = [normalize_column(h) for h in headers]

    df = raw_df.iloc[header_row + 1:].copy()
    df.columns = headers
    df = df.reset_index(drop=True)

    df = df.replace(r"^\s*$", pd.NA, regex=True)
    df = df.dropna(how="all").reset_index(drop=True)

    return df


def first_non_empty_from_duplicate_columns(df, aliases):
    matched_parts = []

    for alias in aliases:
        cols = df.loc[:, df.columns == alias]
        if not cols.empty:
            matched_parts.append(cols)

    if not matched_parts:
        return pd.Series([None] * len(df), index=df.index)

    merged = pd.concat(matched_parts, axis=1)
    merged = merged.replace(r"^\s*$", pd.NA, regex=True)

    return merged.bfill(axis=1).iloc[:, 0]


def build_canonical_dataframe(df):
    alias_groups = {
        "pack_id": ["pack number", "pack id", "pack"],
        "order_id": ["order number", "order id", "order"],
        "date": ["order date", "date"],
        "country": ["country"],
        "status": ["shipment status", "status", "order status"],
        "units": ["units", "quantity", "qty"],
        "revenue": [
            "income per products usd",
            "income per products",
            "income per product usd",
            "revenue",
            "item price",
            "price",
        ],
        "net_amount": [
            "total usd",
            "total",
            "net amount",
            "amount",
            "net",
        ],
        "sku": ["sku", "seller sku", "product sku"],
        "billing_month": [
            "month of your fees billing",
            "billing month",
        ],
    }

    result = pd.DataFrame(index=df.index)

    for final_col, aliases in alias_groups.items():
        result[final_col] = first_non_empty_from_duplicate_columns(df, aliases)

    return result


def chunk_list(data, size):
    for i in range(0, len(data), size):
        yield data[i:i + size]


def show_mercadolibre_orders_import():
    st.subheader("Mercado Libre Orders Import")

    uploaded_file = st.file_uploader(
        "Upload Mercado Libre Orders File",
        type=["xlsx", "csv"],
        key="ml_orders_uploader",
    )

    if uploaded_file is not None:
        try:
            with st.spinner("Reading file..."):
                df_original = load_mercadolibre_file(uploaded_file)

            st.success("File uploaded successfully")

            df = build_canonical_dataframe(df_original)

            required = ["order_id", "sku", "units", "revenue", "net_amount"]
            missing_required = [c for c in required if c not in df.columns]
            if missing_required:
                st.error(f"Missing required columns: {missing_required}")
                return

            df = df[
                ~(
                    df["order_id"].isna()
                    & df["sku"].isna()
                    & df["units"].isna()
                    & df["revenue"].isna()
                    & df["net_amount"].isna()
                )
            ].copy()

            text_cols = ["order_id", "sku", "pack_id", "country", "status", "billing_month"]
            for col in text_cols:
                if col in df.columns:
                    df[col] = df[col].apply(clean_text)

            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"], errors="coerce", utc=True)
                df["date"] = df["date"].dt.tz_convert(None)

            if "units" in df.columns:
                df["units"] = pd.to_numeric(df["units"], errors="coerce")

            if "revenue" in df.columns:
                df["revenue"] = df["revenue"].apply(clean_money)

            if "net_amount" in df.columns:
                df["net_amount"] = df["net_amount"].apply(clean_money)

            df["marketplace"] = "Mercado Libre"
            df["sales_order"] = None
            df["invoice_number"] = None
            df["description"] = None

            df["error"] = ""
            df.loc[df["order_id"].isna(), "error"] += "Missing order_id | "
            df.loc[df["sku"].isna(), "error"] += "Missing sku | "
            df.loc[df["units"].fillna(0) <= 0, "error"] += "Invalid units | "

            df["error"] = df["error"].str.strip()
            df["error"] = df["error"].str.rstrip("|").str.strip()

            valid_df = df[df["error"] == ""].copy()
            invalid_df = df[df["error"] != ""].copy()

            valid_df = valid_df.sort_values(
                by=["date", "order_id", "sku"],
                ascending=[True, True, True],
                na_position="last"
            ).reset_index(drop=True)

            st.markdown("### Import Summary")
            c1, c2, c3 = st.columns(3)
            c1.metric("Total Rows", len(df))
            c2.metric("Valid Rows", len(valid_df))
            c3.metric("Errors", len(invalid_df))

            st.write("### Preview - Valid Rows")
            preview_cols = [
                "pack_id",
                "order_id",
                "date",
                "country",
                "status",
                "units",
                "revenue",
                "net_amount",
                "sku",
                "billing_month",
            ]
            preview_cols = [c for c in preview_cols if c in valid_df.columns]

            st.dataframe(
                valid_df[preview_cols].head(20),
                use_container_width=True,
            )

            if not invalid_df.empty:
                st.write("### Rows With Errors")
                st.dataframe(
                    invalid_df[["order_id", "sku", "units", "error"]].head(20),
                    use_container_width=True,
                )

            if st.button("Save Orders", key="save_ml_orders"):
                if valid_df.empty:
                    st.error("No valid rows to save.")
                    return

                inserted = 0
                duplicates = 0
                errors = 0
                chunk_size = 500

                progress_bar = st.progress(0)
                status_box = st.empty()
                details_box = st.empty()

                try:
                    status_box.info("Checking existing orders in database...")

                    with engine.begin() as conn:
                        existing_rows = conn.execute(
                            text("""
                                SELECT order_id, sku
                                FROM orders
                                WHERE marketplace = 'Mercado Libre'
                            """)
                        ).fetchall()

                    existing_keys = {
                        (str(row[0]).strip(), str(row[1]).strip())
                        for row in existing_rows
                        if row[0] is not None and row[1] is not None
                    }

                    rows_to_insert = []
                    seen_in_file = set()

                    total_valid = len(valid_df)

                    for idx, (_, row) in enumerate(valid_df.iterrows(), start=1):
                        order_id = clean_text(row["order_id"])
                        sku = clean_text(row["sku"])
                        units = safe_int(row["units"])

                        if not order_id or not sku or units <= 0:
                            errors += 1
                            continue

                        key = (str(order_id), str(sku))

                        if key in existing_keys:
                            duplicates += 1
                            continue

                        if key in seen_in_file:
                            duplicates += 1
                            continue

                        seen_in_file.add(key)

                        rows_to_insert.append({
                            "date": row["date"].to_pydatetime() if pd.notna(row["date"]) else None,
                            "marketplace": "Mercado Libre",
                            "order_id": str(order_id),
                            "sku": str(sku),
                            "units": units,
                            "revenue": float(row["revenue"]) if pd.notna(row["revenue"]) else 0.0,
                            "net_amount": float(row["net_amount"]) if pd.notna(row["net_amount"]) else 0.0,
                            "country": clean_text(row["country"]),
                            "description": None,
                            "status": clean_text(row["status"]),
                            "sales_order": None,
                            "invoice_number": None,
                            "pack_id": clean_text(row["pack_id"]),
                            "billing_month": clean_text(row["billing_month"]),
                        })

                        if idx % 100 == 0 or idx == total_valid:
                            progress = min(int((idx / total_valid) * 35), 35)
                            progress_bar.progress(progress)
                            details_box.write(
                                f"Preparing rows... {idx}/{total_valid} checked | "
                                f"Ready to insert: {len(rows_to_insert)} | "
                                f"Duplicates so far: {duplicates} | Errors so far: {errors}"
                            )

                    if not rows_to_insert:
                        progress_bar.progress(100)
                        status_box.warning(
                            f"No new rows to insert. Duplicates: {duplicates} | Errors: {errors}"
                        )
                        return

                    status_box.info("Inserting rows into database...")

                    insert_sql = text("""
                        INSERT INTO orders
                        (
                            date,
                            marketplace,
                            order_id,
                            sku,
                            units,
                            revenue,
                            net_amount,
                            country,
                            description,
                            status,
                            sales_order,
                            invoice_number,
                            pack_id,
                            billing_month
                        )
                        VALUES
                        (
                            :date,
                            :marketplace,
                            :order_id,
                            :sku,
                            :units,
                            :revenue,
                            :net_amount,
                            :country,
                            :description,
                            :status,
                            :sales_order,
                            :invoice_number,
                            :pack_id,
                            :billing_month
                        )
                    """)

                    total_batches = (len(rows_to_insert) + chunk_size - 1) // chunk_size
                    batch_num = 0

                    with engine.begin() as conn:
                        for batch in chunk_list(rows_to_insert, chunk_size):
                            batch_num += 1
                            conn.execute(insert_sql, batch)
                            inserted += len(batch)

                            progress = 35 + int((batch_num / total_batches) * 55)
                            progress_bar.progress(min(progress, 90))
                            details_box.write(
                                f"Inserting batch {batch_num}/{total_batches} | "
                                f"Inserted: {inserted}/{len(rows_to_insert)}"
                            )

                    progress_bar.progress(95)
                    status_box.info("Running FIFO allocation...")

                    try:
                        fifo_result = run_fifo_allocation_core(marketplace_filter="Mercado Libre")
                        progress_bar.progress(100)

                        status_box.success(
                            f"Orders imported successfully. "
                            f"Inserted: {inserted} | Duplicates: {duplicates} | Errors: {errors}"
                        )

                        st.info(
                            f"Automatic FIFO finished. "
                            f"Allocated: {fifo_result.get('allocated_orders', 0)} | "
                            f"Skipped: {fifo_result.get('skipped_orders', 0)} | "
                            f"Partial: {fifo_result.get('partial_orders', 0)} | "
                            f"No stock: {fifo_result.get('no_stock_orders', 0)}"
                        )

                    except Exception as fifo_error:
                        progress_bar.progress(100)
                        status_box.success(
                            f"Orders saved successfully. "
                            f"Inserted: {inserted} | Duplicates: {duplicates} | Errors: {errors}"
                        )
                        st.warning(f"Orders were saved, but FIFO failed: {fifo_error}")

                except Exception as e:
                    progress_bar.progress(100)
                    st.error(f"Fatal DB error while saving: {e}")

        except Exception as e:
            st.error(f"Error processing file: {e}")

    st.divider()
    st.subheader("Mercado Libre Inventory Tools")

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("Run FIFO for Mercado Libre", key="run_fifo_ml_manual"):
            try:
                result = run_fifo_allocation_core(marketplace_filter="Mercado Libre")

                st.success(
                    f"FIFO executed successfully. "
                    f"Allocated: {result.get('allocated_orders', 0)} | "
                    f"Skipped: {result.get('skipped_orders', 0)} | "
                    f"Partial: {result.get('partial_orders', 0)} | "
                    f"No stock: {result.get('no_stock_orders', 0)}"
                )
            except Exception as e:
                st.error(f"Error running FIFO: {e}")

    with col2:
        if st.button("Reset Mercado Libre Inventory + Clear Allocations", key="reset_ml_inventory"):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("""
                            DELETE FROM inventory_allocations
                            WHERE marketplace = 'Mercado Libre'
                        """)
                    )

                    conn.execute(
                        text("""
                            UPDATE inventory_receipts
                            SET remaining_quantity =
                                CASE
                                    WHEN LOWER(COALESCE(receipt_status, '')) = 'received'
                                    THEN quantity
                                    ELSE 0
                                END
                            WHERE marketplace = 'Mercado Libre'
                        """)
                    )

                st.success(
                    "Mercado Libre allocations deleted and inventory reset successfully. "
                    "Only receipts with status 'Received' were restored as available stock."
                )
            except Exception as e:
                st.error(f"Error resetting Mercado Libre inventory: {e}")

    with col3:
        if st.button("Reset + Run FIFO for Mercado Libre", key="reset_and_run_fifo_ml"):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("""
                            DELETE FROM inventory_allocations
                            WHERE marketplace = 'Mercado Libre'
                        """)
                    )

                    conn.execute(
                        text("""
                            UPDATE inventory_receipts
                            SET remaining_quantity =
                                CASE
                                    WHEN LOWER(COALESCE(receipt_status, '')) = 'received'
                                    THEN quantity
                                    ELSE 0
                                END
                            WHERE marketplace = 'Mercado Libre'
                        """)
                    )

                result = run_fifo_allocation_core(marketplace_filter="Mercado Libre")

                st.success(
                    f"Mercado Libre inventory rebuilt successfully. "
                    f"Allocated: {result.get('allocated_orders', 0)} | "
                    f"Skipped: {result.get('skipped_orders', 0)} | "
                    f"Partial: {result.get('partial_orders', 0)} | "
                    f"No stock: {result.get('no_stock_orders', 0)}"
                )
            except Exception as e:
                st.error(f"Error rebuilding Mercado Libre inventory: {e}")