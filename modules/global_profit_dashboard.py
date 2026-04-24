import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_global_profit_dashboard():
    st.subheader("Global Profit Dashboard")

    orders_query = text("""
        SELECT
            date,
            marketplace,
            sku,
            units,
            revenue,
            net_amount
        FROM orders
    """)

    cogs_query = text("""
        SELECT
            marketplace,
            sku,
            SUM(quantity_allocated * cost_per_unit) AS cogs
        FROM inventory_allocations
        GROUP BY marketplace, sku
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)
        cogs_df = pd.read_sql(cogs_query, conn)

    if orders_df.empty:
        st.warning("No orders found.")
        return

    # -------------------------
    # CLEAN
    # -------------------------
    orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")
    orders_df["marketplace"] = orders_df["marketplace"].fillna("").astype(str).str.strip()
    orders_df["sku"] = orders_df["sku"].fillna("").astype(str).str.strip()
    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)

    # fallback
    orders_df["effective_net"] = orders_df["net_amount"]
    orders_df.loc[orders_df["effective_net"] == 0, "effective_net"] = orders_df["revenue"]

    if cogs_df.empty:
        cogs_df = pd.DataFrame(columns=["marketplace", "sku", "cogs"])
    else:
        cogs_df["marketplace"] = cogs_df["marketplace"].fillna("").astype(str).str.strip()
        cogs_df["sku"] = cogs_df["sku"].fillna("").astype(str).str.strip()
        cogs_df["cogs"] = pd.to_numeric(cogs_df["cogs"], errors="coerce").fillna(0)

    # -------------------------
    # FILTERS
    # -------------------------
    st.markdown("### Filters")

    col1, col2, col3 = st.columns(3)

    with col1:
        period = st.selectbox(
            "Period",
            ["Today", "Last 7 Days", "This Month", "Last 30 Days", "Historical", "Custom Range"],
            index=4
        )

    with col2:
        marketplace_options = ["All"] + sorted(
            [x for x in orders_df["marketplace"].dropna().unique().tolist() if x.strip()]
        )
        marketplace_filter = st.selectbox("Marketplace", marketplace_options)

    with col3:
        sku_filter = st.text_input("SKU")

    today = pd.Timestamp.today().normalize()
    start_date = None
    end_date = None

    if period == "Today":
        start_date = today
        end_date = today

    elif period == "Last 7 Days":
        start_date = today - pd.Timedelta(days=6)
        end_date = today

    elif period == "This Month":
        start_date = today.replace(day=1)
        end_date = today

    elif period == "Last 30 Days":
        start_date = today - pd.Timedelta(days=29)
        end_date = today

    elif period == "Custom Range":
        c1, c2 = st.columns(2)
        with c1:
            custom_start = st.date_input("Start Date", value=today.date().replace(day=1))
        with c2:
            custom_end = st.date_input("End Date", value=today.date())

        start_date = pd.to_datetime(custom_start)
        end_date = pd.to_datetime(custom_end)

    filtered_orders = orders_df.copy()
    filtered_cogs = cogs_df.copy()

    if start_date is not None and end_date is not None:
        filtered_orders = filtered_orders[
            (filtered_orders["date"].dt.normalize() >= start_date) &
            (filtered_orders["date"].dt.normalize() <= end_date)
        ]

    if marketplace_filter != "All":
        filtered_orders = filtered_orders[filtered_orders["marketplace"] == marketplace_filter]
        filtered_cogs = filtered_cogs[filtered_cogs["marketplace"] == marketplace_filter]

    if sku_filter:
        filtered_orders = filtered_orders[
            filtered_orders["sku"].str.contains(sku_filter, case=False, na=False)
        ]
        filtered_cogs = filtered_cogs[
            filtered_cogs["sku"].str.contains(sku_filter, case=False, na=False)
        ]

    if filtered_orders.empty:
        st.warning("No data found for selected filters.")
        return

    # -------------------------
    # ORDERS SUMMARY
    # -------------------------
    orders_summary = (
        filtered_orders.groupby(["marketplace", "sku"], dropna=False)
        .agg(
            units_sold=("units", "sum"),
            revenue=("revenue", "sum"),
            net_amount=("effective_net", "sum")
        )
        .reset_index()
    )

    # -------------------------
    # MERGE WITH COGS
    # -------------------------
    df = orders_summary.merge(
        filtered_cogs,
        on=["marketplace", "sku"],
        how="left"
    )

    df["cogs"] = df["cogs"].fillna(0)

    df["gross_profit"] = df["revenue"] - df["cogs"]
    df["net_profit"] = df["net_amount"] - df["cogs"]

    df["margin_pct"] = df.apply(
        lambda row: (row["net_profit"] / row["net_amount"] * 100) if row["net_amount"] > 0 else 0,
        axis=1
    )

    # -------------------------
    # GLOBAL KPIS
    # -------------------------
    colA, colB, colC, colD, colE = st.columns(5)
    colA.metric("Units Sold", int(df["units_sold"].sum()))
    colB.metric("Revenue", f"${df['revenue'].sum():,.2f}")
    colC.metric("Net Amount", f"${df['net_amount'].sum():,.2f}")
    colD.metric("COGS", f"${df['cogs'].sum():,.2f}")
    colE.metric("Net Profit", f"${df['net_profit'].sum():,.2f}")

    st.divider()

    # -------------------------
    # BY MARKETPLACE
    # -------------------------
    st.subheader("Profit by Marketplace")

    marketplace_summary = (
        df.groupby("marketplace", dropna=False)
        .agg(
            units=("units_sold", "sum"),
            revenue=("revenue", "sum"),
            net_amount=("net_amount", "sum"),
            cogs=("cogs", "sum"),
            net_profit=("net_profit", "sum")
        )
        .reset_index()
        .sort_values("net_profit", ascending=False)
    )

    marketplace_summary["margin_pct"] = marketplace_summary.apply(
        lambda row: (row["net_profit"] / row["net_amount"] * 100) if row["net_amount"] > 0 else 0,
        axis=1
    )

    for col in ["revenue", "net_amount", "cogs", "net_profit", "margin_pct"]:
        marketplace_summary[col] = marketplace_summary[col].round(2)

    st.dataframe(marketplace_summary, use_container_width=True, hide_index=True)

    st.divider()

    # -------------------------
    # TOP SKUS BY MARKETPLACE
    # -------------------------
    st.subheader("Top SKUs by Marketplace")

    marketplace_list = [m for m in df["marketplace"].dropna().unique().tolist() if str(m).strip()]
    for market in sorted(marketplace_list):
        market_df = (
            df[df["marketplace"] == market]
            .sort_values("net_profit", ascending=False)
            .head(10)
            .copy()
        )

        if market_df.empty:
            continue

        st.markdown(f"#### {market}")

        display_market_df = market_df.copy()
        for col in ["revenue", "net_amount", "cogs", "net_profit", "margin_pct"]:
            display_market_df[col] = display_market_df[col].round(2)

        st.dataframe(
            display_market_df[
                [
                    "sku",
                    "units_sold",
                    "revenue",
                    "net_amount",
                    "cogs",
                    "net_profit",
                    "margin_pct"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # -------------------------
    # DETAILED VIEW
    # -------------------------
    st.subheader("Detailed View")

    display_df = df.copy()
    for col in ["revenue", "net_amount", "cogs", "gross_profit", "net_profit", "margin_pct"]:
        display_df[col] = display_df[col].round(2)

    display_df = display_df.sort_values(["marketplace", "net_profit"], ascending=[True, False])

    st.dataframe(
        display_df[
            [
                "marketplace",
                "sku",
                "units_sold",
                "revenue",
                "net_amount",
                "cogs",
                "gross_profit",
                "net_profit",
                "margin_pct"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )