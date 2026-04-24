import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_global_alerts_dashboard():
    st.subheader("Global Alerts & Insights Dashboard")

    orders_query = text("""
        SELECT
            date,
            marketplace,
            order_id,
            sku,
            units,
            revenue,
            net_amount,
            status
        FROM orders
    """)

    inventory_query = text("""
        SELECT
            marketplace,
            sku,
            quantity,
            remaining_quantity,
            cost_per_unit
        FROM inventory_receipts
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
        inventory_df = pd.read_sql(inventory_query, conn)
        try:
            cogs_df = pd.read_sql(cogs_query, conn)
        except Exception:
            cogs_df = pd.DataFrame(columns=["marketplace", "sku", "cogs"])

    if orders_df.empty and inventory_df.empty:
        st.warning("No data found.")
        return

    if orders_df.empty:
        orders_df = pd.DataFrame(
            columns=["date", "marketplace", "order_id", "sku", "units", "revenue", "net_amount", "status"]
        )

    if inventory_df.empty:
        inventory_df = pd.DataFrame(
            columns=["marketplace", "sku", "quantity", "remaining_quantity", "cost_per_unit"]
        )

    if cogs_df.empty:
        cogs_df = pd.DataFrame(columns=["marketplace", "sku", "cogs"])

    # -------------------------
    # CLEAN
    # -------------------------
    orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")

    for col in ["marketplace", "sku", "order_id", "status"]:
        if col in orders_df.columns:
            orders_df[col] = orders_df[col].fillna("").astype(str).str.strip()

    for col in ["marketplace", "sku"]:
        if col in inventory_df.columns:
            inventory_df[col] = inventory_df[col].fillna("").astype(str).str.strip()

    for col in ["marketplace", "sku"]:
        if col in cogs_df.columns:
            cogs_df[col] = cogs_df[col].fillna("").astype(str).str.strip()

    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)
    orders_df["effective_net"] = orders_df["net_amount"]
    orders_df.loc[orders_df["effective_net"] == 0, "effective_net"] = orders_df["revenue"]

    inventory_df["quantity"] = pd.to_numeric(inventory_df["quantity"], errors="coerce").fillna(0)
    inventory_df["remaining_quantity"] = pd.to_numeric(inventory_df["remaining_quantity"], errors="coerce").fillna(0)
    inventory_df["cost_per_unit"] = pd.to_numeric(inventory_df["cost_per_unit"], errors="coerce").fillna(0)
    inventory_df["inventory_value"] = inventory_df["remaining_quantity"] * inventory_df["cost_per_unit"]

    cogs_df["cogs"] = pd.to_numeric(cogs_df["cogs"], errors="coerce").fillna(0)

    # -------------------------
    # FILTERS
    # -------------------------
    st.markdown("### Filters")

    col1, col2 = st.columns(2)

    with col1:
        period = st.selectbox(
            "Period",
            ["Today", "Last 7 Days", "This Month", "Last 30 Days", "Historical", "Custom Range"],
            index=4
        )

    with col2:
        marketplace_options = ["All"] + sorted(
            [x for x in orders_df["marketplace"].dropna().unique().tolist() if str(x).strip()]
        )
        marketplace_filter = st.selectbox("Marketplace", marketplace_options)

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
    filtered_inventory = inventory_df.copy()
    filtered_cogs = cogs_df.copy()

    if start_date is not None and end_date is not None:
        filtered_orders = filtered_orders[
            (filtered_orders["date"].dt.normalize() >= start_date) &
            (filtered_orders["date"].dt.normalize() <= end_date)
        ]

    if marketplace_filter != "All":
        filtered_orders = filtered_orders[filtered_orders["marketplace"] == marketplace_filter]
        filtered_inventory = filtered_inventory[filtered_inventory["marketplace"] == marketplace_filter]
        filtered_cogs = filtered_cogs[filtered_cogs["marketplace"] == marketplace_filter]

    # -------------------------
    # SUMMARIES
    # -------------------------
    orders_summary = (
        filtered_orders.groupby(["marketplace", "sku"], dropna=False)
        .agg(
            orders=("order_id", "nunique"),
            units_sold=("units", "sum"),
            revenue=("revenue", "sum"),
            net_amount=("effective_net", "sum")
        )
        .reset_index()
    ) if not filtered_orders.empty else pd.DataFrame(
        columns=["marketplace", "sku", "orders", "units_sold", "revenue", "net_amount"]
    )

    inventory_summary = (
        filtered_inventory.groupby(["marketplace", "sku"], dropna=False)
        .agg(
            units_received=("quantity", "sum"),
            units_remaining=("remaining_quantity", "sum"),
            inventory_value=("inventory_value", "sum")
        )
        .reset_index()
    ) if not filtered_inventory.empty else pd.DataFrame(
        columns=["marketplace", "sku", "units_received", "units_remaining", "inventory_value"]
    )

    summary = inventory_summary.merge(orders_summary, on=["marketplace", "sku"], how="outer")
    summary = summary.merge(filtered_cogs, on=["marketplace", "sku"], how="left")

    for col in ["units_received", "units_remaining", "inventory_value", "orders", "units_sold", "revenue", "net_amount", "cogs"]:
        summary[col] = pd.to_numeric(summary[col], errors="coerce").fillna(0)

    summary["profit"] = summary["net_amount"] - summary["cogs"]
    summary["margin_pct"] = summary.apply(
        lambda row: (row["profit"] / row["net_amount"] * 100) if row["net_amount"] > 0 else 0,
        axis=1
    )

    # Pending / cancelled / returned heuristics from filtered orders
    base_orders = filtered_orders.copy()

    pending_orders = base_orders[
        ~base_orders["status"].str.contains("cancel|refund|return|devol", case=False, na=False)
    ].copy()

    cancelled_orders = base_orders[
        base_orders["status"].str.contains("cancel", case=False, na=False)
    ].copy()

    returned_orders = base_orders[
        base_orders["status"].str.contains("return|refund|devol", case=False, na=False)
    ].copy()

    # Alerts / insights
    low_stock_df = summary[(summary["units_remaining"] > 0) & (summary["units_remaining"] <= 5)].copy()
    out_of_stock_df = summary[summary["units_remaining"] <= 0].copy()
    negative_profit_df = summary[summary["profit"] < 0].copy()
    high_inventory_value_df = summary.sort_values("inventory_value", ascending=False).head(10).copy()
    top_revenue_df = summary.sort_values("revenue", ascending=False).head(10).copy()
    top_profit_df = summary.sort_values("profit", ascending=False).head(10).copy()
    top_units_df = summary.sort_values("units_sold", ascending=False).head(10).copy()
    slow_moving_df = summary[
        (summary["units_remaining"] > 0) & (summary["units_sold"] <= 1)
    ].sort_values("inventory_value", ascending=False).head(20).copy()

    # KPIs
    colA, colB, colC, colD = st.columns(4)
    colA.metric("Low Stock SKUs", int(low_stock_df["sku"].nunique()) if not low_stock_df.empty else 0)
    colB.metric("Out of Stock SKUs", int(out_of_stock_df["sku"].nunique()) if not out_of_stock_df.empty else 0)
    colC.metric("Negative Profit SKUs", int(negative_profit_df["sku"].nunique()) if not negative_profit_df.empty else 0)
    colD.metric("Slow Moving SKUs", int(slow_moving_df["sku"].nunique()) if not slow_moving_df.empty else 0)

    colE, colF, colG = st.columns(3)
    colE.metric("Pending Orders", int(pending_orders["order_id"].nunique()) if not pending_orders.empty else 0)
    colF.metric("Cancelled Orders", int(cancelled_orders["order_id"].nunique()) if not cancelled_orders.empty else 0)
    colG.metric("Returned Orders", int(returned_orders["order_id"].nunique()) if not returned_orders.empty else 0)

    st.divider()

    left, right = st.columns(2)

    with left:
        st.markdown("### Low Stock")
        if low_stock_df.empty:
            st.info("No low stock SKUs.")
        else:
            display = low_stock_df[["marketplace", "sku", "units_remaining", "units_sold", "inventory_value"]].copy()
            display["inventory_value"] = display["inventory_value"].round(2)
            st.dataframe(display, use_container_width=True, hide_index=True)

    with right:
        st.markdown("### Negative Profit SKUs")
        if negative_profit_df.empty:
            st.info("No negative profit SKUs.")
        else:
            display = negative_profit_df[["marketplace", "sku", "net_amount", "cogs", "profit", "margin_pct"]].copy()
            for col in ["net_amount", "cogs", "profit", "margin_pct"]:
                display[col] = display[col].round(2)
            st.dataframe(display, use_container_width=True, hide_index=True)

    st.divider()

    left2, right2 = st.columns(2)

    with left2:
        st.markdown("### Top SKUs by Revenue")
        if top_revenue_df.empty:
            st.info("No revenue data.")
        else:
            display = top_revenue_df[["marketplace", "sku", "revenue", "net_amount", "units_sold"]].copy()
            display["revenue"] = display["revenue"].round(2)
            display["net_amount"] = display["net_amount"].round(2)
            st.dataframe(display, use_container_width=True, hide_index=True)

    with right2:
        st.markdown("### Top SKUs by Profit")
        if top_profit_df.empty:
            st.info("No profit data.")
        else:
            display = top_profit_df[["marketplace", "sku", "profit", "net_amount", "cogs", "margin_pct"]].copy()
            for col in ["profit", "net_amount", "cogs", "margin_pct"]:
                display[col] = display[col].round(2)
            st.dataframe(display, use_container_width=True, hide_index=True)

    st.divider()

    left3, right3 = st.columns(2)

    with left3:
        st.markdown("### Top SKUs by Units Sold")
        if top_units_df.empty:
            st.info("No sales data.")
        else:
            display = top_units_df[["marketplace", "sku", "units_sold", "revenue", "net_amount"]].copy()
            display["revenue"] = display["revenue"].round(2)
            display["net_amount"] = display["net_amount"].round(2)
            st.dataframe(display, use_container_width=True, hide_index=True)

    with right3:
        st.markdown("### Inventory Value At Risk")
        if high_inventory_value_df.empty:
            st.info("No inventory data.")
        else:
            display = high_inventory_value_df[["marketplace", "sku", "units_remaining", "inventory_value"]].copy()
            display["inventory_value"] = display["inventory_value"].round(2)
            st.dataframe(display, use_container_width=True, hide_index=True)

    st.divider()

    st.markdown("### Slow Moving Inventory")
    if slow_moving_df.empty:
        st.info("No slow moving SKUs.")
    else:
        display = slow_moving_df[["marketplace", "sku", "units_remaining", "units_sold", "inventory_value"]].copy()
        display["inventory_value"] = display["inventory_value"].round(2)
        st.dataframe(display, use_container_width=True, hide_index=True)