import streamlit as st
import pandas as pd
import numpy as np
from sqlalchemy import text
from db import engine


DAYS_IN_PERIOD = 365
OVERRIDES_TABLE = "inventory_health_overrides"


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def clean_col_name(col):
    return str(col).strip().lower().replace(" ", "_").replace("-", "_")


def format_status(status):
    status_map = {
        "Healthy": "🟢 Healthy",
        "Low Stock": "🟡 Low Stock",
        "Out of Stock": "🔴 Out of Stock",
        "Excess": "🟣 Excess",
        "No Data": "⚫ No Data",
    }
    return status_map.get(str(status).strip(), str(status).strip())


def sort_priority(status):
    priority = {
        "Out of Stock": 1,
        "Low Stock": 2,
        "Excess": 3,
        "Healthy": 4,
        "No Data": 5,
    }
    return priority.get(status, 99)


def table_exists(table_name):
    query = text("""
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name = :table_name
        )
    """)
    with engine.connect() as conn:
        return bool(conn.execute(query, {"table_name": table_name}).scalar())


def get_table_columns(table_name):
    query = text("""
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = :table_name
        ORDER BY ordinal_position
    """)
    with engine.connect() as conn:
        rows = conn.execute(query, {"table_name": table_name}).fetchall()
    return [r[0] for r in rows]


def find_col(columns, possible_names):
    normalized = {clean_col_name(c): c for c in columns}
    for name in possible_names:
        key = clean_col_name(name)
        if key in normalized:
            return normalized[key]
    return None


def create_overrides_table_if_needed():
    query = text(f"""
        CREATE TABLE IF NOT EXISTS {OVERRIDES_TABLE} (
            sku TEXT PRIMARY KEY,
            manual_dos NUMERIC,
            manual_status TEXT,
            updated_at TIMESTAMP DEFAULT NOW()
        )
    """)
    with engine.begin() as conn:
        conn.execute(query)


def load_overrides():
    if not table_exists(OVERRIDES_TABLE):
        return pd.DataFrame(columns=["sku", "manual_dos", "manual_status", "updated_at"])

    query = text(f"""
        SELECT sku, manual_dos, manual_status, updated_at
        FROM {OVERRIDES_TABLE}
    """)
    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        return pd.DataFrame(columns=["sku", "manual_dos", "manual_status", "updated_at"])

    df["sku"] = df["sku"].astype(str).str.strip()
    return df


def save_overrides(override_df):
    if override_df.empty:
        return

    create_overrides_table_if_needed()

    save_df = override_df.copy()
    save_df["sku"] = save_df["sku"].astype(str).str.strip()
    save_df["manual_dos"] = pd.to_numeric(save_df["manual_dos"], errors="coerce")
    save_df["manual_status"] = save_df["manual_status"].astype(str).str.strip()

    allowed = {"Healthy", "Low Stock", "Out of Stock", "Excess", "No Data"}
    save_df = save_df[save_df["manual_status"].isin(allowed)].copy()

    with engine.begin() as conn:
        for _, row in save_df.iterrows():
            conn.execute(
                text(f"""
                    INSERT INTO {OVERRIDES_TABLE} (sku, manual_dos, manual_status, updated_at)
                    VALUES (:sku, :manual_dos, :manual_status, NOW())
                    ON CONFLICT (sku)
                    DO UPDATE SET
                        manual_dos = EXCLUDED.manual_dos,
                        manual_status = EXCLUDED.manual_status,
                        updated_at = NOW()
                """),
                {
                    "sku": row["sku"],
                    "manual_dos": None if pd.isna(row["manual_dos"]) else float(row["manual_dos"]),
                    "manual_status": row["manual_status"],
                }
            )


def delete_override_for_sku(sku):
    with engine.begin() as conn:
        conn.execute(
            text(f"DELETE FROM {OVERRIDES_TABLE} WHERE sku = :sku"),
            {"sku": sku}
        )


def build_receipts_query():
    table_name = "inventory_receipts"

    if not table_exists(table_name):
        return None, f"Table '{table_name}' does not exist."

    cols = get_table_columns(table_name)

    sku_col = find_col(cols, ["sku"])
    qty_col = find_col(cols, ["quantity", "qty", "received_quantity"])
    remaining_qty_col = find_col(cols, ["remaining_quantity", "remaining_qty"])
    marketplace_col = find_col(cols, ["marketplace"])
    receipt_status_col = find_col(cols, ["receipt_status", "status"])

    if not sku_col:
        return None, "inventory_receipts is missing a SKU column."
    if not qty_col:
        return None, "inventory_receipts is missing a quantity column."
    if not remaining_qty_col:
        return None, "inventory_receipts is missing remaining_quantity."

    marketplace_filter = f"AND {marketplace_col} = 'Amazon'" if marketplace_col else ""
    status_filter = f"AND LOWER(TRIM(COALESCE({receipt_status_col}, ''))) = 'received'" if receipt_status_col else ""

    query = f"""
        SELECT
            TRIM({sku_col}) AS sku,
            COALESCE(SUM({qty_col}), 0) AS total_sent_units,
            COALESCE(SUM({remaining_qty_col}), 0) AS available_stock
        FROM {table_name}
        WHERE 1=1
          {marketplace_filter}
          {status_filter}
        GROUP BY TRIM({sku_col})
    """
    return query, None


def build_orders_query():
    table_name = "orders"

    if not table_exists(table_name):
        return None, "orders table does not exist. Sold units from orders will default to 0."

    cols = get_table_columns(table_name)

    sku_col = find_col(cols, ["sku"])
    units_col = find_col(cols, ["units", "quantity", "qty", "item_quantity"])
    marketplace_col = find_col(cols, ["marketplace"])

    if not sku_col or not units_col:
        return None, "orders is missing one of these required columns: sku, units."

    marketplace_filter = f"AND {marketplace_col} = 'Amazon'" if marketplace_col else ""

    query = f"""
        SELECT
            TRIM({sku_col}) AS sku,
            COALESCE(SUM({units_col}), 0) AS total_units_sold
        FROM {table_name}
        WHERE 1=1
          {marketplace_filter}
        GROUP BY TRIM({sku_col})
    """
    return query, None


def classify_inventory_status_from_values(available_stock, dos):
    if pd.isna(available_stock):
        available_stock = 0

    if available_stock <= 0:
        return "Out of Stock"
    if pd.isna(dos):
        return "No Data"
    if dos < 14:
        return "Low Stock"
    if dos > 180:
        return "Excess"
    return "Healthy"


def load_inventory_data():
    receipts_query, receipts_error = build_receipts_query()
    if receipts_error:
        raise ValueError(receipts_error)

    orders_query, orders_warning = build_orders_query()

    with engine.connect() as conn:
        receipts_df = pd.read_sql(text(receipts_query), conn)
        if orders_query:
            orders_df = pd.read_sql(text(orders_query), conn)
        else:
            orders_df = pd.DataFrame(columns=["sku", "total_units_sold"])

    return receipts_df, orders_df, orders_warning


def build_inventory_health_df():
    receipts_df, orders_df, orders_warning = load_inventory_data()

    if receipts_df.empty:
        return pd.DataFrame(), orders_warning

    receipts_df = receipts_df.copy()
    receipts_df["sku"] = receipts_df["sku"].astype(str).str.strip()
    receipts_df["sku_key"] = receipts_df["sku"].str.upper()

    if not orders_df.empty:
        orders_df = orders_df.copy()
        orders_df["sku"] = orders_df["sku"].astype(str).str.strip()
        orders_df["sku_key"] = orders_df["sku"].str.upper()
        df = receipts_df.merge(
            orders_df.drop(columns=["sku"], errors="ignore"),
            on="sku_key",
            how="left"
        )
    else:
        df = receipts_df.copy()
        df["total_units_sold"] = 0

    df["total_sent_units"] = pd.to_numeric(df["total_sent_units"], errors="coerce").fillna(0)
    df["available_stock"] = pd.to_numeric(df["available_stock"], errors="coerce").fillna(0)
    df["total_units_sold"] = pd.to_numeric(df.get("total_units_sold", 0), errors="coerce").fillna(0)

    df["sold_units"] = (df["total_sent_units"] - df["available_stock"]).clip(lower=0)
    df["avg_daily_sales"] = df["sold_units"] / DAYS_IN_PERIOD
    df["dos"] = np.where(
        df["avg_daily_sales"] > 0,
        df["available_stock"] / df["avg_daily_sales"],
        np.nan
    )
    df["difference_vs_orders"] = (df["total_units_sold"] - df["sold_units"]).fillna(0)
    df["inventory_status"] = [
        classify_inventory_status_from_values(stock, dos)
        for stock, dos in zip(df["available_stock"], df["dos"])
    ]

    df = df.sort_values(by=["sku"]).drop_duplicates(subset=["sku"], keep="first").reset_index(drop=True)
    return df, orders_warning


def apply_preview_overrides(base_df, edited_override_df):
    preview_map = edited_override_df.copy()
    preview_map["sku"] = preview_map["sku"].astype(str).str.strip()
    preview_map["manual_dos"] = pd.to_numeric(preview_map["manual_dos"], errors="coerce")
    preview_map["manual_status"] = preview_map["manual_status"].astype(str).str.strip()

    df = base_df.copy()
    df = df.drop(columns=["manual_dos", "manual_status"], errors="ignore")
    df = df.merge(preview_map[["sku", "manual_dos", "manual_status"]], on="sku", how="left")

    df["dos_final"] = np.where(df["manual_dos"].notna(), df["manual_dos"], df["dos"])

    allowed = {"Healthy", "Low Stock", "Out of Stock", "Excess", "No Data"}
    status_manual_clean = df["manual_status"].where(df["manual_status"].isin(allowed), np.nan)

    recalculated_status = [
        classify_inventory_status_from_values(stock, dos)
        for stock, dos in zip(df["available_stock"], df["dos_final"])
    ]

    df["status_final"] = np.where(
        status_manual_clean.notna(),
        status_manual_clean,
        recalculated_status
    )

    df["status_display"] = pd.Series(df["status_final"]).apply(format_status)
    df["sort_priority"] = pd.Series(df["status_final"]).map(sort_priority)
    df["is_overridden"] = np.where(
        df["manual_dos"].notna() | status_manual_clean.notna(),
        "Yes",
        "No"
    )
    return df


def show_amazon_inventory_health():
    st.subheader("Amazon Inventory Health")
    st.caption("Sent Units, Sold Units, DOS and manual overrides that persist after refresh.")

    try:
        create_overrides_table_if_needed()
        base_df, orders_warning = build_inventory_health_df()
    except Exception as e:
        st.error(f"Could not build Amazon Inventory Health: {e}")
        return

    if orders_warning:
        st.warning(orders_warning)

    if base_df.empty:
        st.warning("No Amazon inventory data found.")
        return

    overrides_df = load_overrides()

    editor_df = base_df[["sku", "dos", "inventory_status"]].copy()
    editor_df = editor_df.rename(columns={"dos": "manual_dos", "inventory_status": "manual_status"})

    if not overrides_df.empty:
        editor_df = editor_df.drop(columns=["manual_dos", "manual_status"]).merge(
            overrides_df[["sku", "manual_dos", "manual_status"]],
            on="sku",
            how="left"
        )
        editor_df["manual_dos"] = np.where(editor_df["manual_dos"].notna(), editor_df["manual_dos"], base_df["dos"])
        editor_df["manual_status"] = np.where(
            editor_df["manual_status"].notna() & (editor_df["manual_status"].astype(str).str.strip() != ""),
            editor_df["manual_status"],
            base_df["inventory_status"]
        )

    st.markdown("### Manual Override")

    edited_override_df = st.data_editor(
        editor_df[["sku", "manual_dos", "manual_status"]],
        use_container_width=True,
        hide_index=True,
        height=350,
        column_config={
            "sku": st.column_config.TextColumn("SKU", disabled=True),
            "manual_dos": st.column_config.NumberColumn("Manual DOS", step=1, format="%.1f"),
            "manual_status": st.column_config.SelectboxColumn(
                "Manual Status",
                options=["Healthy", "Low Stock", "Out of Stock", "Excess", "No Data"]
            ),
        },
        key="inventory_health_manual_editor"
    )

    col_save, col_reset = st.columns(2)

    with col_save:
        if st.button("💾 Save Overrides", use_container_width=True):
            save_overrides(edited_override_df[["sku", "manual_dos", "manual_status"]])
            st.success("Overrides saved successfully.")
            st.rerun()

    with col_reset:
        selected_reset_sku = st.selectbox(
            "Reset one SKU override",
            options=[""] + sorted(base_df["sku"].dropna().astype(str).unique().tolist()),
            key="reset_override_sku"
        )
        if st.button("🗑 Reset Selected Override", use_container_width=True):
            if selected_reset_sku:
                delete_override_for_sku(selected_reset_sku)
                st.success(f"Override reset for {selected_reset_sku}.")
                st.rerun()
            else:
                st.warning("Select a SKU first.")

    # ESTE es el dataframe que debe usar TODO lo de abajo
    final_df = apply_preview_overrides(base_df, edited_override_df)

    st.markdown("### Filters")
    col1, col2 = st.columns(2)

    with col1:
        sku_filter = st.text_input("SKU")

    with col2:
        status_filter = st.selectbox(
            "Status",
            ["All", "Healthy", "Low Stock", "Out of Stock", "Excess", "No Data"]
        )

    filtered_df = final_df.copy()

    if sku_filter:
        filtered_df = filtered_df[
            filtered_df["sku"].astype(str).str.contains(sku_filter, case=False, na=False)
        ]

    if status_filter != "All":
        filtered_df = filtered_df[filtered_df["status_final"] == status_filter]

    if filtered_df.empty:
        st.warning("No data found for selected filters.")
        return

    healthy_count = int((filtered_df["status_final"] == "Healthy").sum())
    low_stock_count = int((filtered_df["status_final"] == "Low Stock").sum())
    out_of_stock_count = int((filtered_df["status_final"] == "Out of Stock").sum())
    excess_count = int((filtered_df["status_final"] == "Excess").sum())

    total_sent_units = int(filtered_df["total_sent_units"].sum())
    total_sold_units = int(filtered_df["sold_units"].sum())
    total_available_units = int(filtered_df["available_stock"].sum())

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Healthy", healthy_count)
    k2.metric("Low Stock", low_stock_count)
    k3.metric("Out of Stock", out_of_stock_count)
    k4.metric("Excess", excess_count)

    st.divider()

    s1, s2, s3 = st.columns(3)
    s1.metric("Sent Units", total_sent_units)
    s2.metric("Sold Units", total_sold_units)
    s3.metric("Available Units", total_available_units)

    display_df = filtered_df.copy()

    for col in ["total_sent_units", "sold_units", "available_stock", "dos_final"]:
        if col in display_df.columns:
            display_df[col] = pd.to_numeric(display_df[col], errors="coerce")

    display_df["dos_final"] = display_df["dos_final"].round(1)

    display_df = display_df.sort_values(
        by=["sort_priority", "dos_final", "available_stock"],
        ascending=[True, False, False]
    ).reset_index(drop=True)

    display_df = display_df.rename(columns={
        "sku": "SKU",
        "total_sent_units": "Sent Units",
        "sold_units": "Sold Units",
        "dos_final": "DOS",
        "status_display": "Status",
        "is_overridden": "Manual Override",
    })

    st.subheader("Amazon Inventory Health Detail")
    st.dataframe(
        display_df[["SKU", "Sent Units", "Sold Units", "DOS", "Status", "Manual Override"]],
        use_container_width=True,
        hide_index=True,
        height=700
    )

    with st.expander("Validation vs Orders"):
        validation_df = filtered_df.copy()
        validation_df["difference_vs_orders"] = pd.to_numeric(validation_df["difference_vs_orders"], errors="coerce").fillna(0)
        validation_df = validation_df.rename(columns={
            "sku": "SKU",
            "total_units_sold": "Sold From Orders",
            "sold_units": "Sold From Stock Logic",
            "difference_vs_orders": "Difference",
        })
        st.dataframe(
            validation_df[["SKU", "Sold From Orders", "Sold From Stock Logic", "Difference"]],
            use_container_width=True,
            hide_index=True,
            height=300
        )