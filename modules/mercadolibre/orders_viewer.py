import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def show_mercadolibre_orders_viewer():
    st.subheader("Mercado Libre Orders Viewer")

    query = text("""
        SELECT
            date,
            order_id,
            pack_id,
            sku,
            units,
            revenue,
            net_amount,
            country,
            status,
            billing_month
        FROM orders
        WHERE marketplace = 'Mercado Libre'
        ORDER BY date DESC NULLS LAST, order_id DESC
    """)

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        st.warning("No Mercado Libre orders found.")
        return

    # -------------------------
    # CLEAN
    # -------------------------
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)
    df["net_amount"] = pd.to_numeric(df["net_amount"], errors="coerce").fillna(0)

    text_cols = ["order_id", "pack_id", "sku", "country", "status", "billing_month"]
    for col in text_cols:
        df[col] = df[col].apply(clean_text)

    df["date_only"] = df["date"].dt.date

    # -------------------------
    # FILTERS
    # -------------------------
    st.markdown("### Filters")

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        sku_filter = st.text_input("SKU")

    with col2:
        order_filter = st.text_input("Order ID")

    with col3:
        country_options = ["All"] + sorted([x for x in df["country"].unique().tolist() if x])
        country_filter = st.selectbox("Country", country_options)

    with col4:
        status_options = ["All"] + sorted([x for x in df["status"].unique().tolist() if x])
        status_filter = st.selectbox("Status", status_options)

    col5, col6, col7 = st.columns(3)

    with col5:
        billing_options = ["All"] + sorted([x for x in df["billing_month"].unique().tolist() if x])
        billing_filter = st.selectbox("Billing Month", billing_options)

    with col6:
        pack_filter = st.text_input("Pack ID")

    with col7:
        date_filter_mode = st.selectbox(
            "Date Filter",
            ["All", "Exact Day", "Date Range"]
        )

    exact_date = None
    start_date = None
    end_date = None

    available_dates = df["date_only"].dropna()

    if date_filter_mode == "Exact Day":
        default_exact_date = available_dates.max() if not available_dates.empty else None
        exact_date = st.date_input(
            "Select exact day",
            value=default_exact_date,
            key="ml_exact_date"
        )

    elif date_filter_mode == "Date Range":
        min_date = available_dates.min() if not available_dates.empty else None
        max_date = available_dates.max() if not available_dates.empty else None

        cdate1, cdate2 = st.columns(2)

        with cdate1:
            start_date = st.date_input(
                "Start date",
                value=min_date,
                key="ml_start_date"
            )

        with cdate2:
            end_date = st.date_input(
                "End date",
                value=max_date,
                key="ml_end_date"
            )

    # -------------------------
    # APPLY FILTERS
    # -------------------------
    filtered = df.copy()

    if sku_filter:
        filtered = filtered[
            filtered["sku"].str.contains(sku_filter, case=False, na=False)
        ]

    if order_filter:
        filtered = filtered[
            filtered["order_id"].str.contains(order_filter, case=False, na=False)
        ]

    if pack_filter:
        filtered = filtered[
            filtered["pack_id"].str.contains(pack_filter, case=False, na=False)
        ]

    if country_filter != "All":
        filtered = filtered[filtered["country"] == country_filter]

    if status_filter != "All":
        filtered = filtered[filtered["status"] == status_filter]

    if billing_filter != "All":
        filtered = filtered[filtered["billing_month"] == billing_filter]

    if date_filter_mode == "Exact Day" and exact_date is not None:
        filtered = filtered[filtered["date_only"] == exact_date]

    if date_filter_mode == "Date Range" and start_date is not None and end_date is not None:
        if start_date > end_date:
            st.error("Start date cannot be greater than end date.")
            return

        filtered = filtered[
            (filtered["date_only"] >= start_date) &
            (filtered["date_only"] <= end_date)
        ]

    # -------------------------
    # SUMMARY
    # -------------------------
    st.markdown("### Summary")

    colA, colB, colC, colD = st.columns(4)
    colA.metric("Orders", int(filtered["order_id"].nunique()) if not filtered.empty else 0)
    colB.metric("Units", int(filtered["units"].sum()) if not filtered.empty else 0)
    colC.metric("Revenue", f"${filtered['revenue'].sum():,.2f}" if not filtered.empty else "$0.00")
    colD.metric("Net Received", f"${filtered['net_amount'].sum():,.2f}" if not filtered.empty else "$0.00")

    st.divider()

    if filtered.empty:
        st.warning("No results found with the selected filters.")
        return

    # -------------------------
    # TOP SKUs
    # -------------------------
    sku_summary = (
        filtered.groupby("sku", dropna=False)
        .agg(
            units=("units", "sum"),
            revenue=("revenue", "sum"),
            net=("net_amount", "sum"),
            orders=("order_id", "nunique")
        )
        .reset_index()
    )

    sku_summary["units"] = pd.to_numeric(sku_summary["units"], errors="coerce").fillna(0)
    sku_summary["revenue"] = pd.to_numeric(sku_summary["revenue"], errors="coerce").fillna(0)
    sku_summary["net"] = pd.to_numeric(sku_summary["net"], errors="coerce").fillna(0)
    sku_summary["orders"] = pd.to_numeric(sku_summary["orders"], errors="coerce").fillna(0)

    col_top1, col_top2 = st.columns(2)

    with col_top1:
        st.subheader("Top SKUs by Revenue")

        top_skus_revenue = (
            sku_summary
            .sort_values(["revenue", "units"], ascending=[False, False])
            .head(10)
            .reset_index(drop=True)
        )

        st.dataframe(
            top_skus_revenue,
            use_container_width=True,
            hide_index=True
        )

    with col_top2:
        st.subheader("Top SKUs by Units Sold")

        top_skus_units = (
            sku_summary
            .sort_values(["units", "revenue"], ascending=[False, False])
            .head(10)
            .reset_index(drop=True)
        )

        st.dataframe(
            top_skus_units,
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # -------------------------
    # MAIN TABLE
    # -------------------------
    display_df = filtered.copy()
    display_df = display_df.sort_values(
        by=["date", "order_id", "sku"],
        ascending=[False, False, True],
        na_position="last"
    ).reset_index(drop=True)

    display_df["date"] = pd.to_datetime(display_df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    display_df["units"] = pd.to_numeric(display_df["units"], errors="coerce").fillna(0)
    display_df["revenue"] = pd.to_numeric(display_df["revenue"], errors="coerce").fillna(0).round(2)
    display_df["net_amount"] = pd.to_numeric(display_df["net_amount"], errors="coerce").fillna(0).round(2)

    st.subheader("Orders Detail")

    st.dataframe(
        display_df[
            [
                "date",
                "order_id",
                "pack_id",
                "sku",
                "units",
                "revenue",
                "net_amount",
                "country",
                "status",
                "billing_month"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )