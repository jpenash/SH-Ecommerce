import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine
from io import BytesIO


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def show_inventory_health_dashboard():
    st.subheader("Mercado Libre Inventory Health Dashboard")

    st.caption(
        "This report uses the latest Mercado Libre sales date in the database, "
        "not today's date. New inventory with less than 30 days in stock is not marked as Without Sales."
    )

    LONG_TERM_DAYS_THRESHOLD = 30
    NEW_INVENTORY_DAYS_THRESHOLD = 30
    SLOW_MOVING_WEEKS_THRESHOLD = 8

    cutoff_query = text("""
        SELECT MAX(date)::date AS cutoff_date
        FROM orders
        WHERE marketplace = 'Mercado Libre'
          AND COALESCE(net_amount, 0) > 0
          AND LOWER(TRIM(COALESCE(status, ''))) NOT IN (
              'cancelled',
              'canceled',
              'package canceled by mercado libre',
              'package cancelled by mercado libre'
          )
    """)

    with engine.connect() as conn:
        cutoff_df = pd.read_sql(cutoff_query, conn)

    if cutoff_df.empty or pd.isna(cutoff_df.loc[0, "cutoff_date"]):
        st.warning("No valid Mercado Libre sales found to calculate inventory health.")
        return

    cutoff_date = pd.to_datetime(cutoff_df.loc[0, "cutoff_date"]).date()
    start_30d = cutoff_date - pd.Timedelta(days=29)

    st.info(f"Sales window used: {start_30d} to {cutoff_date}")

    inventory_query = text("""
        SELECT
            marketplace,
            sku,
            MAX(description) AS product,
            SUM(remaining_quantity) AS suitable_for_sale,
            MAX(received_date)::date AS last_received_date,
            MIN(received_date)::date AS oldest_received_date
        FROM inventory_receipts
        WHERE remaining_quantity > 0
          AND LOWER(TRIM(COALESCE(receipt_status, ''))) = 'received'
          AND marketplace = 'Mercado Libre'
        GROUP BY marketplace, sku
    """)

    sales_30d_query = text("""
        SELECT
            marketplace,
            sku,
            SUM(units) AS sales_last_30_days
        FROM orders
        WHERE marketplace = 'Mercado Libre'
          AND date::date BETWEEN :start_30d AND :cutoff_date
          AND COALESCE(net_amount, 0) > 0
          AND LOWER(TRIM(COALESCE(status, ''))) NOT IN (
              'cancelled',
              'canceled',
              'package canceled by mercado libre',
              'package cancelled by mercado libre'
          )
        GROUP BY marketplace, sku
    """)

    last_sale_query = text("""
        SELECT
            marketplace,
            sku,
            MAX(date)::date AS last_sale_date
        FROM orders
        WHERE marketplace = 'Mercado Libre'
          AND date::date <= :cutoff_date
          AND COALESCE(net_amount, 0) > 0
          AND LOWER(TRIM(COALESCE(status, ''))) NOT IN (
              'cancelled',
              'canceled',
              'package canceled by mercado libre',
              'package cancelled by mercado libre'
          )
        GROUP BY marketplace, sku
    """)

    long_term_query = text("""
        SELECT
            marketplace,
            sku,
            SUM(remaining_quantity) AS long_term_stored_units
        FROM inventory_receipts
        WHERE marketplace = 'Mercado Libre'
          AND remaining_quantity > 0
          AND LOWER(TRIM(COALESCE(receipt_status, ''))) = 'received'
          AND received_date::date <= :long_term_cutoff
        GROUP BY marketplace, sku
    """)

    with engine.connect() as conn:
        inventory_df = pd.read_sql(inventory_query, conn)
        sales_30d_df = pd.read_sql(
            sales_30d_query,
            conn,
            params={
                "start_30d": start_30d,
                "cutoff_date": cutoff_date
            }
        )
        last_sale_df = pd.read_sql(
            last_sale_query,
            conn,
            params={"cutoff_date": cutoff_date}
        )
        long_term_df = pd.read_sql(
            long_term_query,
            conn,
            params={
                "long_term_cutoff": cutoff_date - pd.Timedelta(days=LONG_TERM_DAYS_THRESHOLD)
            }
        )

    if inventory_df.empty:
        st.warning("No Mercado Libre inventory with available stock found.")
        return

    df = inventory_df.merge(
        sales_30d_df,
        on=["marketplace", "sku"],
        how="left"
    ).merge(
        last_sale_df,
        on=["marketplace", "sku"],
        how="left"
    ).merge(
        long_term_df,
        on=["marketplace", "sku"],
        how="left"
    )

    for col in ["marketplace", "sku", "product"]:
        df[col] = df[col].apply(clean_text)

    numeric_cols = [
        "suitable_for_sale",
        "sales_last_30_days",
        "long_term_stored_units"
    ]

    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    df["last_received_date"] = pd.to_datetime(df["last_received_date"], errors="coerce")
    df["oldest_received_date"] = pd.to_datetime(df["oldest_received_date"], errors="coerce")
    df["last_sale_date"] = pd.to_datetime(df["last_sale_date"], errors="coerce")

    cutoff_ts = pd.to_datetime(cutoff_date)

    df["days_in_stock"] = (
        cutoff_ts - df["oldest_received_date"].dt.normalize()
    ).dt.days

    df["days_in_stock"] = df["days_in_stock"].fillna(0)

    df["avg_weekly_sales"] = df["sales_last_30_days"] / 4

    def weeks_to_cover_number(row):
        sales_30d = row["sales_last_30_days"]
        stock = row["suitable_for_sale"]

        if sales_30d <= 0:
            return None

        avg_weekly = sales_30d / 4

        if avg_weekly <= 0:
            return None

        return round(stock / avg_weekly, 2)

    df["weeks_to_cover_value"] = df.apply(weeks_to_cover_number, axis=1)

    def weeks_to_cover_text(row):
        weeks = row["weeks_to_cover_value"]

        if pd.isna(weeks):
            return "-"

        if weeks <= 1:
            return "Up to 1 week"
        elif weeks <= 4:
            return "Up to 4 weeks"
        elif weeks <= 5:
            return "Up to 5 weeks"
        elif weeks <= 6:
            return "Up to 6 weeks"
        elif weeks <= 8:
            return "Up to 8 weeks"
        elif weeks <= 9:
            return "Up to 9 weeks"
        elif weeks <= 10:
            return "Up to 10 weeks"
        else:
            return "Up to 12 weeks"

    df["weeks_to_cover_sales"] = df.apply(weeks_to_cover_text, axis=1)

    def sales_last_30_days_text(row):
        if row["sales_last_30_days"] <= 0 and row["days_in_stock"] >= NEW_INVENTORY_DAYS_THRESHOLD:
            return "Without sales"

        return int(row["sales_last_30_days"])

    df["sales_last_30_days_text"] = df.apply(sales_last_30_days_text, axis=1)

    def calculate_slow_moving_units(row):
        without_sales_and_mature = (
            row["sales_last_30_days"] <= 0
            and row["days_in_stock"] >= NEW_INVENTORY_DAYS_THRESHOLD
        )

        over_8_weeks = (
            pd.notna(row["weeks_to_cover_value"])
            and row["weeks_to_cover_value"] > SLOW_MOVING_WEEKS_THRESHOLD
        )

        if without_sales_and_mature or over_8_weeks:
            return row["suitable_for_sale"]

        return 0

    df["units_from_slow_moving_listings"] = df.apply(calculate_slow_moving_units, axis=1)

    def status(row):
        if row["sales_last_30_days"] <= 0 and row["days_in_stock"] < NEW_INVENTORY_DAYS_THRESHOLD:
            return "Too new"

        if row["sales_last_30_days"] <= 0 and row["days_in_stock"] >= NEW_INVENTORY_DAYS_THRESHOLD:
            return "Without sales"

        if pd.notna(row["weeks_to_cover_value"]):
            if row["weeks_to_cover_value"] > 12:
                return "Over 12 weeks"
            if row["weeks_to_cover_value"] > 8:
                return "Over 8 weeks"
            if row["weeks_to_cover_value"] > 4:
                return "Over 4 weeks"

        return "Healthy"

    df["status"] = df.apply(status, axis=1)

    st.markdown("### Filters")

    c1, c2, c3 = st.columns(3)

    with c1:
        sku_filter = st.text_input("SKU")

    with c2:
        status_filter = st.selectbox(
            "Status",
            [
                "All",
                "Too new",
                "Without sales",
                "Over 4 weeks",
                "Over 8 weeks",
                "Over 12 weeks",
                "Healthy"
            ]
        )

    with c3:
        min_stock = st.number_input(
            "Min Suitable for Sale",
            min_value=0,
            value=0,
            step=1
        )

    filtered_df = df.copy()

    if sku_filter:
        filtered_df = filtered_df[
            filtered_df["sku"].str.contains(sku_filter, case=False, na=False)
        ]

    if status_filter != "All":
        filtered_df = filtered_df[filtered_df["status"] == status_filter]

    if min_stock > 0:
        filtered_df = filtered_df[filtered_df["suitable_for_sale"] >= min_stock]

    if filtered_df.empty:
        st.warning("No data found for selected filters.")
        return

    total_stock = filtered_df["suitable_for_sale"].sum()
    total_sales_30d = filtered_df["sales_last_30_days"].sum()
    total_long_term = filtered_df["long_term_stored_units"].sum()
    total_slow_moving = filtered_df["units_from_slow_moving_listings"].sum()

    k1, k2, k3, k4 = st.columns(4)

    k1.metric("Suitable for Sale", int(total_stock))
    k2.metric("Sales Last 30 Days", int(total_sales_30d))
    k3.metric("Long-Term Stored Units", int(total_long_term))
    k4.metric("Slow-Moving Units", int(total_slow_moving))

    st.divider()

    display_df = filtered_df.copy()

    display_df["suitable_for_sale"] = display_df["suitable_for_sale"].round(0).astype(int)
    display_df["sales_last_30_days"] = display_df["sales_last_30_days"].round(0).astype(int)
    display_df["long_term_stored_units"] = display_df["long_term_stored_units"].round(0).astype(int)
    display_df["units_from_slow_moving_listings"] = display_df["units_from_slow_moving_listings"].round(0).astype(int)
    display_df["days_in_stock"] = display_df["days_in_stock"].round(0).astype(int)

    export_df = display_df[
        [
            "sku",
            "product",
            "suitable_for_sale",
            "sales_last_30_days_text",
            "weeks_to_cover_sales",
            "long_term_stored_units",
            "units_from_slow_moving_listings",
            "days_in_stock",
            "status",
            "last_received_date",
            "last_sale_date"
        ]
    ].copy()

    export_df = export_df.rename(
        columns={
            "sku": "SKU",
            "product": "Product",
            "suitable_for_sale": "Suitable for sale",
            "sales_last_30_days_text": "Sales last 30 days (u.)",
            "weeks_to_cover_sales": "Weeks to cover sales",
            "long_term_stored_units": "Long-term stored units",
            "units_from_slow_moving_listings": "Units from slow-moving listings",
            "days_in_stock": "Days in stock",
            "status": "Status",
            "last_received_date": "Last received date",
            "last_sale_date": "Last sale date"
        }
    )

    st.subheader("Inventory Health by SKU")

    csv_data = export_df.to_csv(index=False).encode("utf-8")

    excel_buffer = BytesIO()

    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        export_df.to_excel(writer, index=False, sheet_name="Inventory Health")

    excel_data = excel_buffer.getvalue()

    d1, d2 = st.columns(2)

    with d1:
        st.download_button(
            label="Download CSV",
            data=csv_data,
            file_name="mercado_libre_inventory_health.csv",
            mime="text/csv",
            use_container_width=True
        )

    with d2:
        st.download_button(
            label="Download Excel",
            data=excel_data,
            file_name="mercado_libre_inventory_health.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

    st.dataframe(
        export_df,
        use_container_width=True,
        hide_index=True
    )