import re
from io import BytesIO

import pandas as pd
import streamlit as st
from sqlalchemy import text

from db import engine
from modules.inventory.fifo_profit import run_fifo_allocation_core


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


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


def chunk_list(items, chunk_size=500):
    for i in range(0, len(items), chunk_size):
        yield items[i:i + chunk_size]


def clean_sku_basic(sku: str) -> str:
    if not sku:
        return ""
    sku = str(sku).strip().upper()
    sku = re.sub(r"\s+", "", sku)
    return sku


def normalize_amazon_sku(sku: str) -> str:
    """
    Keep this as a helper/preview normalization only.
    Do NOT rely on this alone for FIFO matching.
    """
    sku = clean_sku_basic(sku)
    if sku.endswith("CC"):
        return sku[:-2]
    return sku


def candidate_skus_for_match(raw_sku: str):
    raw = clean_sku_basic(raw_sku)

    candidates = []
    if raw:
        candidates.append(raw)

    if raw.endswith("CC"):
        raw_minus_cc = raw[:-2]
        if raw_minus_cc and raw_minus_cc not in candidates:
            candidates.append(raw_minus_cc)

    return candidates


def resolve_amazon_sku(raw_sku: str, inventory_skus: set):
    """
    Match priority:
    1) exact raw SKU
    2) raw SKU without trailing CC
    3) no match
    """
    cleaned_inventory = {clean_sku_basic(x) for x in inventory_skus if clean_text(x) != ""}

    candidates = candidate_skus_for_match(raw_sku)

    for idx, candidate in enumerate(candidates):
        if candidate in cleaned_inventory:
            if idx == 0:
                return candidate, "EXACT_RAW"
            return candidate, "RAW_MINUS_CC"

    return "", "NO_MATCH"


def find_column(columns, candidates):
    normalized = {str(c).strip().lower(): c for c in columns}
    for candidate in candidates:
        if candidate.lower() in normalized:
            return normalized[candidate.lower()]
    return None


def show_amazon_orders_import():
    st.subheader("Amazon Orders Import")
    st.caption(
        "Upload Amazon Detail Page Sales & Traffic, enter Sales Dashboard totals, "
        "match SKU against Amazon inventory, save adjusted sales, and run FIFO automatically."
    )

    uploaded_file = st.file_uploader(
        "Upload Amazon Detail Page Sales & Traffic report",
        type=["csv", "xlsx", "xls"],
        key="amazon_adjusted_sales_uploader"
    )

    col_a, col_b = st.columns(2)
    with col_a:
        report_date_from = st.date_input("Report Start Date", key="amazon_report_date_from")
    with col_b:
        report_date_to = st.date_input("Report End Date", key="amazon_report_date_to")

    st.write("### Sales Dashboard Totals")
    col1, col2 = st.columns(2)
    with col1:
        dashboard_units = st.number_input(
            "Units Ordered (Sales Dashboard)",
            min_value=0.0,
            step=1.0,
            format="%.0f",
            key="amazon_dashboard_units"
        )
    with col2:
        dashboard_revenue = st.number_input(
            "Revenue (Sales Dashboard)",
            min_value=0.0,
            step=0.01,
            format="%.2f",
            key="amazon_dashboard_revenue"
        )

    if uploaded_file is not None:
        try:
            if uploaded_file.name.lower().endswith(".csv"):
                df = pd.read_csv(uploaded_file, dtype=str)
            else:
                df = pd.read_excel(uploaded_file, dtype=str)

            st.success("File uploaded successfully")

            st.write("### Original Columns")
            st.write(list(df.columns))

            sku_col = find_column(df.columns, [
                "SKU", "sku", "Merchant SKU", "merchant sku", "merchant-sku"
            ])

            asin_col = find_column(df.columns, [
                "(Child) ASIN", "Child ASIN", "child asin", "ASIN", "asin"
            ])

            units_col = find_column(df.columns, [
                "Units Ordered", "units ordered"
            ])

            units_b2b_col = find_column(df.columns, [
                "Units Ordered - B2B", "units ordered - b2b"
            ])

            revenue_col = find_column(df.columns, [
                "Total money",
                "Ordered Product Sales",
                "ordered product sales"
            ])

            st.write("### Detected Columns")
            st.write({
                "sku_col": sku_col,
                "asin_col": asin_col,
                "units_col": units_col,
                "units_b2b_col": units_b2b_col,
                "revenue_col": revenue_col,
            })

            missing = []
            if not sku_col:
                missing.append("SKU")
            if not units_col:
                missing.append("Units Ordered")
            if not revenue_col:
                missing.append("Revenue")

            if missing:
                st.error(f"Missing required columns in file: {missing}")
                return

            work_df = df.copy()

            work_df[sku_col] = work_df[sku_col].apply(clean_text)

            if asin_col:
                work_df[asin_col] = work_df[asin_col].apply(clean_text)
            else:
                work_df["__child_asin__"] = ""
                asin_col = "__child_asin__"

            work_df[units_col] = pd.to_numeric(work_df[units_col], errors="coerce").fillna(0)

            if units_b2b_col:
                work_df[units_b2b_col] = pd.to_numeric(work_df[units_b2b_col], errors="coerce").fillna(0)
            else:
                work_df["__units_b2b__"] = 0.0
                units_b2b_col = "__units_b2b__"

            work_df[revenue_col] = work_df[revenue_col].apply(clean_money)

            work_df = work_df[
                (work_df[sku_col] != "") &
                (
                    (work_df[units_col] > 0) |
                    (work_df[units_b2b_col] > 0) |
                    (work_df[revenue_col] > 0)
                )
            ].copy()

            st.write(f"Rows after cleaning: {len(work_df)}")

            if work_df.empty:
                st.warning("No valid rows found after cleaning.")
                return

            grouped = (
                work_df.groupby([sku_col, asin_col], dropna=False, as_index=False)
                .agg({
                    units_col: "sum",
                    units_b2b_col: "sum",
                    revenue_col: "sum",
                })
            )

            grouped.rename(columns={
                sku_col: "raw_sku",
                asin_col: "child_asin",
                units_col: "units_ordered",
                units_b2b_col: "units_ordered_b2b",
                revenue_col: "ordered_product_sales",
            }, inplace=True)

            grouped["raw_sku"] = grouped["raw_sku"].apply(clean_text)
            grouped["child_asin"] = grouped["child_asin"].apply(clean_text)
            grouped["normalized_sku"] = grouped["raw_sku"].apply(normalize_amazon_sku)
            grouped["business_total_units"] = grouped["units_ordered"] + grouped["units_ordered_b2b"]

            business_units_total = float(grouped["business_total_units"].sum())
            business_revenue_total = float(grouped["ordered_product_sales"].sum())

            st.write("### Calculated Totals From File")
            st.write({
                "business_units_total": round(business_units_total, 4),
                "business_revenue_total": round(business_revenue_total, 4),
            })

            if business_units_total <= 0:
                st.error("Business report units total is 0.")
                return

            if business_revenue_total <= 0:
                st.error("Business report revenue total is 0.")
                return

            if dashboard_units <= 0:
                st.error("Please enter a valid Sales Dashboard Units Ordered value.")
                return

            if dashboard_revenue <= 0:
                st.error("Please enter a valid Sales Dashboard Revenue value.")
                return

            factor_units = dashboard_units / business_units_total
            factor_revenue = dashboard_revenue / business_revenue_total

            grouped["adjusted_units"] = grouped["business_total_units"] * factor_units
            grouped["adjusted_revenue"] = grouped["ordered_product_sales"] * factor_revenue
            grouped["report_date_from"] = pd.Timestamp(report_date_from).date()
            grouped["report_date_to"] = pd.Timestamp(report_date_to).date()
            grouped["report_label"] = f"{report_date_from} to {report_date_to}"
            grouped["report_source"] = "Amazon Detail Page Sales & Traffic + Sales Dashboard"
            grouped["units_factor"] = factor_units
            grouped["revenue_factor"] = factor_revenue

            # -------------------------------------------------
            # MATCH AGAINST AMAZON INVENTORY
            # -------------------------------------------------
            inventory_df = pd.read_sql(
                """
                SELECT DISTINCT sku
                FROM inventory_receipts
                WHERE marketplace = 'Amazon'
                """,
                engine
            )

            inventory_skus = set(inventory_df["sku"].dropna().astype(str).tolist())

            matched_skus = []
            match_types = []

            for _, row in grouped.iterrows():
                matched_sku, match_type = resolve_amazon_sku(row["raw_sku"], inventory_skus)
                matched_skus.append(matched_sku)
                match_types.append(match_type)

            grouped["matched_sku"] = matched_skus
            grouped["match_type"] = match_types

            matched_count = int((grouped["match_type"] != "NO_MATCH").sum())
            unmatched_count = int((grouped["match_type"] == "NO_MATCH").sum())

            st.write("### Summary")
            summary_df = pd.DataFrame([
                {"metric": "Business Units Total", "value": round(business_units_total, 4)},
                {"metric": "Dashboard Units Total", "value": round(dashboard_units, 4)},
                {"metric": "Units Factor", "value": round(factor_units, 8)},
                {"metric": "Business Revenue Total", "value": round(business_revenue_total, 4)},
                {"metric": "Dashboard Revenue Total", "value": round(dashboard_revenue, 4)},
                {"metric": "Revenue Factor", "value": round(factor_revenue, 8)},
                {"metric": "Unique SKUs", "value": int(len(grouped))},
                {"metric": "Matched SKUs", "value": matched_count},
                {"metric": "Unmatched SKUs", "value": unmatched_count},
            ])
            st.dataframe(summary_df, use_container_width=True)

            st.write("### Preview Ready To Save")
            st.dataframe(
                grouped[
                    [
                        "raw_sku",
                        "normalized_sku",
                        "matched_sku",
                        "match_type",
                        "child_asin",
                        "units_ordered",
                        "units_ordered_b2b",
                        "business_total_units",
                        "adjusted_units",
                        "ordered_product_sales",
                        "adjusted_revenue",
                    ]
                ].head(50),
                use_container_width=True
            )

            unmatched_df = grouped[grouped["match_type"] == "NO_MATCH"].copy()
            if not unmatched_df.empty:
                st.warning(f"There are {len(unmatched_df)} SKU(s) with NO_MATCH against Amazon inventory.")
                st.write("### Unmatched SKU Preview")
                st.dataframe(
                    unmatched_df[
                        [
                            "raw_sku",
                            "normalized_sku",
                            "matched_sku",
                            "match_type",
                            "adjusted_units",
                            "adjusted_revenue",
                        ]
                    ].head(100),
                    use_container_width=True
                )

            output = BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                summary_df.to_excel(writer, sheet_name="Summary", index=False)
                grouped.to_excel(writer, sheet_name="Adjusted_SKU", index=False)
                if not unmatched_df.empty:
                    unmatched_df.to_excel(writer, sheet_name="Unmatched_SKU", index=False)
            output.seek(0)

            st.download_button(
                label="Download Adjusted Preview Excel",
                data=output,
                file_name="amazon_adjusted_preview.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="download_amazon_adjusted_preview"
            )

            if st.button("Save Amazon Adjusted Sales + Run FIFO", key="save_amazon_adjusted_sales"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                error_examples = []
                inserted = 0

                records = []
                for _, row in grouped.iterrows():
                    try:
                        records.append({
                            "report_date_from": pd.Timestamp(row["report_date_from"]).date(),
                            "report_date_to": pd.Timestamp(row["report_date_to"]).date(),
                            "report_label": clean_text(row["report_label"]),
                            "report_source": clean_text(row["report_source"]),
                            "raw_sku": clean_text(row["raw_sku"]),
                            "normalized_sku": clean_text(row["normalized_sku"]),
                            "matched_sku": clean_text(row["matched_sku"]),
                            "match_type": clean_text(row["match_type"]),
                            "child_asin": clean_text(row["child_asin"]),
                            "units_ordered": float(row["units_ordered"]),
                            "units_ordered_b2b": float(row["units_ordered_b2b"]),
                            "business_total_units": float(row["business_total_units"]),
                            "adjusted_units": float(row["adjusted_units"]),
                            "ordered_product_sales": float(row["ordered_product_sales"]),
                            "adjusted_revenue": float(row["adjusted_revenue"]),
                            "units_factor": float(row["units_factor"]),
                            "revenue_factor": float(row["revenue_factor"]),
                        })
                    except Exception as e:
                        if len(error_examples) < 20:
                            error_examples.append({
                                "raw_sku": clean_text(row.get("raw_sku", "")),
                                "reason": str(e),
                            })

                if not records:
                    st.error("No valid records available to save.")
                    if error_examples:
                        st.write("### Error examples")
                        st.dataframe(pd.DataFrame(error_examples), use_container_width=True)
                    return

                delete_sql = text("""
                    DELETE FROM amazon_sales_adjusted
                    WHERE report_date_from = :report_date_from
                      AND report_date_to = :report_date_to
                """)

                insert_sql = text("""
                    INSERT INTO amazon_sales_adjusted
                    (
                        report_date_from,
                        report_date_to,
                        report_label,
                        report_source,
                        raw_sku,
                        normalized_sku,
                        matched_sku,
                        match_type,
                        child_asin,
                        units_ordered,
                        units_ordered_b2b,
                        business_total_units,
                        adjusted_units,
                        ordered_product_sales,
                        adjusted_revenue,
                        units_factor,
                        revenue_factor
                    )
                    VALUES
                    (
                        :report_date_from,
                        :report_date_to,
                        :report_label,
                        :report_source,
                        :raw_sku,
                        :normalized_sku,
                        :matched_sku,
                        :match_type,
                        :child_asin,
                        :units_ordered,
                        :units_ordered_b2b,
                        :business_total_units,
                        :adjusted_units,
                        :ordered_product_sales,
                        :adjusted_revenue,
                        :units_factor,
                        :revenue_factor
                    )
                """)

                total_records = len(records)
                total_batches = (total_records + 500 - 1) // 500

                try:
                    with st.spinner("Saving Amazon adjusted sales... please wait"):
                        with engine.begin() as conn:
                            conn.execute(
                                delete_sql,
                                {
                                    "report_date_from": pd.Timestamp(report_date_from).date(),
                                    "report_date_to": pd.Timestamp(report_date_to).date(),
                                }
                            )

                            for batch_num, batch in enumerate(chunk_list(records, 500), start=1):
                                try:
                                    conn.execute(insert_sql, batch)
                                    inserted += len(batch)
                                except Exception:
                                    for rec in batch:
                                        try:
                                            conn.execute(insert_sql, rec)
                                            inserted += 1
                                        except Exception as row_error:
                                            if len(error_examples) < 20:
                                                error_examples.append({
                                                    "raw_sku": rec["raw_sku"],
                                                    "matched_sku": rec["matched_sku"],
                                                    "match_type": rec["match_type"],
                                                    "reason": str(row_error),
                                                })

                                pct = int((batch_num / total_batches) * 100)
                                progress_bar.progress(min(pct, 100))
                                status_text.info(
                                    f"Batch {batch_num:,} of {total_batches:,} | "
                                    f"Inserted: {inserted:,} | "
                                    f"Errors captured: {len(error_examples):,}"
                                )

                    progress_bar.progress(100)

                    st.success(
                        f"Amazon adjusted sales import completed. "
                        f"Inserted: {inserted} | "
                        f"Errors captured: {len(error_examples)}"
                    )

                    if error_examples:
                        st.write("### Error examples")
                        st.dataframe(pd.DataFrame(error_examples), use_container_width=True)

                    if inserted == 0:
                        st.error("No rows were inserted.")
                        return

                    with engine.begin() as conn:
                        verify_df = pd.read_sql(
                            text("""
                                SELECT
                                    COUNT(*) AS total_rows,
                                    SUM(units_ordered) AS units_ordered,
                                    SUM(units_ordered_b2b) AS units_ordered_b2b,
                                    SUM(business_total_units) AS business_total_units,
                                    SUM(adjusted_units) AS adjusted_units,
                                    SUM(ordered_product_sales) AS ordered_product_sales,
                                    SUM(adjusted_revenue) AS adjusted_revenue
                                FROM amazon_sales_adjusted
                            """),
                            conn
                        )

                    st.write("### Database Verification")
                    st.dataframe(verify_df, use_container_width=True)

                    try:
                        fifo_result = run_fifo_allocation_core(
                            marketplace_filter="Amazon",
                            source_type="amazon_sales_adjusted"
                        )

                        st.info(
                            f"Automatic FIFO finished. "
                            f"Allocated: {fifo_result.get('allocated_orders', 0)} | "
                            f"Skipped: {fifo_result.get('skipped_orders', 0)} | "
                            f"Partial: {fifo_result.get('partial_orders', 0)} | "
                            f"No stock: {fifo_result.get('no_stock_orders', 0)} | "
                            f"Allocated cost: {fifo_result.get('allocated_cost', 0)}"
                        )
                    except TypeError:
                        st.warning(
                            "Adjusted sales were saved, but your FIFO function does not yet accept "
                            "source_type='amazon_sales_adjusted'. Update run_fifo_allocation_core."
                        )
                    except Exception as fifo_error:
                        st.warning(f"Adjusted sales were saved, but FIFO failed: {fifo_error}")

                except Exception as e:
                    st.error(f"Error during save process: {e}")

        except Exception as e:
            st.error(f"Error processing file: {e}")

    st.divider()
    st.subheader("Amazon Inventory Tools")

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("Run FIFO for Amazon", key="run_fifo_amazon_manual"):
            try:
                result = run_fifo_allocation_core(
                    marketplace_filter="Amazon",
                    source_type="amazon_sales_adjusted"
                )

                st.success(
                    f"FIFO executed successfully. "
                    f"Allocated: {result.get('allocated_orders', 0)} | "
                    f"Skipped: {result.get('skipped_orders', 0)} | "
                    f"Partial: {result.get('partial_orders', 0)} | "
                    f"No stock: {result.get('no_stock_orders', 0)} | "
                    f"Allocated cost: {result.get('allocated_cost', 0)}"
                )
            except Exception as e:
                st.error(f"Error running FIFO: {e}")

    with col2:
        if st.button("Reset Amazon Inventory + Clear Allocations", key="reset_amazon_inventory"):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("""
                            DELETE FROM inventory_allocations
                            WHERE marketplace = 'Amazon'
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
                            WHERE marketplace = 'Amazon'
                        """)
                    )

                st.success(
                    "Amazon allocations deleted and inventory reset successfully. "
                    "Only receipts with status 'Received' were restored as available stock."
                )
            except Exception as e:
                st.error(f"Error resetting Amazon inventory: {e}")

    with col3:
        if st.button("Reset + Run FIFO for Amazon", key="reset_and_run_fifo_amazon"):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("""
                            DELETE FROM inventory_allocations
                            WHERE marketplace = 'Amazon'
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
                            WHERE marketplace = 'Amazon'
                        """)
                    )

                result = run_fifo_allocation_core(
                    marketplace_filter="Amazon",
                    source_type="amazon_sales_adjusted"
                )

                st.success(
                    f"Amazon inventory rebuilt successfully. "
                    f"Allocated: {result.get('allocated_orders', 0)} | "
                    f"Skipped: {result.get('skipped_orders', 0)} | "
                    f"Partial: {result.get('partial_orders', 0)} | "
                    f"No stock: {result.get('no_stock_orders', 0)} | "
                    f"Allocated cost: {result.get('allocated_cost', 0)}"
                )
            except Exception as e:
                st.error(f"Error rebuilding Amazon inventory: {e}")