import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def show_orders_viewer():
    st.subheader("Orders Viewer")

    # -------------------------
    # LOAD DATA
    # -------------------------
    with engine.connect() as conn:
        df_orders = pd.read_sql(
            text("""
                SELECT
                    id,
                    date,
                    marketplace,
                    order_id,
                    sku,
                    units,
                    revenue
                FROM orders
            """),
            conn
        )

        df_amazon = pd.read_sql(
            text("""
                SELECT
                    id,
                    report_date_to AS date,
                    'Amazon' AS marketplace,
                    report_label AS order_id,
                    normalized_sku AS sku,
                    adjusted_units AS units,
                    adjusted_revenue AS revenue
                FROM amazon_sales_adjusted
            """),
            conn
        )

    if df_orders.empty and df_amazon.empty:
        st.warning("No orders found.")
        return

    # -------------------------
    # STANDARDIZE / COMBINE
    # -------------------------
    if df_orders.empty:
        df_orders = pd.DataFrame(columns=["id", "date", "marketplace", "order_id", "sku", "units", "revenue"])

    if df_amazon.empty:
        df_amazon = pd.DataFrame(columns=["id", "date", "marketplace", "order_id", "sku", "units", "revenue"])

    df = pd.concat([df_orders, df_amazon], ignore_index=True)

    # -------------------------
    # CLEAN
    # -------------------------
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["marketplace"] = df["marketplace"].apply(clean_text)
    df["order_id"] = df["order_id"].apply(clean_text)
    df["sku"] = df["sku"].apply(clean_text)
    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)
    df["date_only"] = df["date"].dt.date

    # -------------------------
    # MARKETPLACES
    # -------------------------
    marketplace_list = ["All"] + sorted(
        [x for x in df["marketplace"].dropna().astype(str).unique().tolist() if x.strip()]
    )

    # -------------------------
    # FILTERS
    # -------------------------
    st.markdown("### Filters")

    col1, col2, col3 = st.columns(3)

    with col1:
        marketplace_filter = st.selectbox("Marketplace", marketplace_list)

    with col2:
        order_id_filter = st.text_input("Search Order ID / Report Label")

    with col3:
        sku_filter = st.text_input("Search SKU")

    col4 = st.columns(1)[0]
    with col4:
        date_filter_mode = st.selectbox(
            "Date Filter",
            ["All", "Exact Day", "Date Range"],
            key="orders_viewer_date_filter_mode"
        )

    # -------------------------
    # APPLY FILTERS
    # -------------------------
    filtered = df.copy()

    if marketplace_filter != "All":
        filtered = filtered[filtered["marketplace"] == marketplace_filter]

    if order_id_filter:
        filtered = filtered[
            filtered["order_id"].str.contains(order_id_filter.strip(), case=False, na=False)
        ]

    if sku_filter:
        filtered = filtered[
            filtered["sku"].str.contains(sku_filter.strip(), case=False, na=False)
        ]

    # -------------------------
    # DATE FILTERS
    # -------------------------
    available_dates = filtered["date_only"].dropna()
    exact_date = None
    start_date = None
    end_date = None

    if date_filter_mode == "Exact Day":
        default_exact_date = available_dates.max() if not available_dates.empty else None
        exact_date = st.date_input(
            "Select exact day",
            value=default_exact_date,
            key="orders_viewer_exact_date"
        )

        if exact_date is not None:
            filtered = filtered[filtered["date_only"] == exact_date]

    elif date_filter_mode == "Date Range":
        min_date = available_dates.min() if not available_dates.empty else None
        max_date = available_dates.max() if not available_dates.empty else None

        d1, d2 = st.columns(2)

        with d1:
            start_date = st.date_input(
                "Start date",
                value=min_date,
                key="orders_viewer_start_date"
            )

        with d2:
            end_date = st.date_input(
                "End date",
                value=max_date,
                key="orders_viewer_end_date"
            )

        if start_date is not None and end_date is not None:
            if start_date > end_date:
                st.error("Start date cannot be greater than end date.")
                return

            filtered = filtered[
                (filtered["date_only"] >= start_date) &
                (filtered["date_only"] <= end_date)
            ]

    if filtered.empty:
        st.warning("No orders found for the selected filters.")
        return

    # -------------------------
    # KPIs
    # -------------------------
    st.markdown("### Summary")

    k1, k2, k3, k4 = st.columns(4)

    unique_orders = filtered["order_id"].nunique()
    total_rows = len(filtered)
    total_units = float(filtered["units"].sum())
    total_revenue = float(filtered["revenue"].sum())

    k1.metric("Unique Orders", int(unique_orders))
    k2.metric("Rows", int(total_rows))
    k3.metric("Units", f"{total_units:,.2f}")
    k4.metric("Revenue", f"${total_revenue:,.2f}")

    st.divider()

    # -------------------------
    # TOP SKUS
    # -------------------------
    sku_summary = (
        filtered.groupby("sku", dropna=False)
        .agg(
            units=("units", "sum"),
            revenue=("revenue", "sum"),
            orders=("order_id", "nunique")
        )
        .reset_index()
        .sort_values(["revenue", "units"], ascending=[False, False])
    )

    sku_summary["units"] = pd.to_numeric(sku_summary["units"], errors="coerce").fillna(0).round(2)
    sku_summary["revenue"] = pd.to_numeric(sku_summary["revenue"], errors="coerce").fillna(0).round(2)

    st.subheader("Top SKUs")
    st.dataframe(
        sku_summary.head(10),
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    # -------------------------
    # DETAIL TABLE
    # -------------------------
    display_df = filtered.copy()
    display_df = display_df.sort_values(
        by=["date", "id"],
        ascending=[False, False],
        na_position="last"
    ).reset_index(drop=True)

    display_df["date"] = pd.to_datetime(display_df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    display_df["units"] = pd.to_numeric(display_df["units"], errors="coerce").fillna(0).round(2)
    display_df["revenue"] = pd.to_numeric(display_df["revenue"], errors="coerce").fillna(0).round(2)

    st.subheader("Orders Detail")
    st.dataframe(
        display_df[
            [
                "id",
                "date",
                "marketplace",
                "order_id",
                "sku",
                "units",
                "revenue"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )