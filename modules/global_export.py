import streamlit as st
import pandas as pd
from sqlalchemy import text
from io import BytesIO
from db import engine


def show_global_export():
    st.subheader("Global Export")

    st.markdown("### Filters")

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

    orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")
    orders_df["marketplace"] = orders_df["marketplace"].fillna("").astype(str).str.strip()
    orders_df["sku"] = orders_df["sku"].fillna("").astype(str).str.strip()
    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)
    orders_df["effective_net"] = orders_df["net_amount"]
    orders_df.loc[orders_df["effective_net"] == 0, "effective_net"] = orders_df["revenue"]

    inventory_df["marketplace"] = inventory_df["marketplace"].fillna("").astype(str).str.strip()
    inventory_df["sku"] = inventory_df["sku"].fillna("").astype(str).str.strip()
    inventory_df["quantity"] = pd.to_numeric(inventory_df["quantity"], errors="coerce").fillna(0)
    inventory_df["remaining_quantity"] = pd.to_numeric(inventory_df["remaining_quantity"], errors="coerce").fillna(0)
    inventory_df["cost_per_unit"] = pd.to_numeric(inventory_df["cost_per_unit"], errors="coerce").fillna(0)
    inventory_df["inventory_value"] = inventory_df["remaining_quantity"] * inventory_df["cost_per_unit"]

    cogs_df["marketplace"] = cogs_df["marketplace"].fillna("").astype(str).str.strip()
    cogs_df["sku"] = cogs_df["sku"].fillna("").astype(str).str.strip()
    cogs_df["cogs"] = pd.to_numeric(cogs_df["cogs"], errors="coerce").fillna(0)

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

    # Profit summary
    orders_summary = (
        filtered_orders.groupby(["marketplace", "sku"], dropna=False)
        .agg(
            units_sold=("units", "sum"),
            revenue=("revenue", "sum"),
            net_amount=("effective_net", "sum")
        )
        .reset_index()
    ) if not filtered_orders.empty else pd.DataFrame(
        columns=["marketplace", "sku", "units_sold", "revenue", "net_amount"]
    )

    profit_df = orders_summary.merge(filtered_cogs, on=["marketplace", "sku"], how="left")
    profit_df["cogs"] = pd.to_numeric(profit_df["cogs"], errors="coerce").fillna(0)
    profit_df["gross_profit"] = profit_df["revenue"] - profit_df["cogs"]
    profit_df["net_profit"] = profit_df["net_amount"] - profit_df["cogs"]
    profit_df["margin_pct"] = profit_df.apply(
        lambda row: (row["net_profit"] / row["net_amount"] * 100) if row["net_amount"] > 0 else 0,
        axis=1
    )

    # Cashflow summary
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

    cashflow_summary = (
        filtered_orders.groupby("marketplace", dropna=False)
        .agg(
            orders=("order_id", "nunique"),
            units=("units", "sum"),
            revenue=("revenue", "sum"),
            expected_cash=("effective_net", "sum")
        )
        .reset_index()
    ) if not filtered_orders.empty else pd.DataFrame(
        columns=["marketplace", "orders", "units", "revenue", "expected_cash"]
    )

    inventory_market_summary = (
        filtered_inventory.groupby("marketplace", dropna=False)
        .agg(
            units_remaining=("remaining_quantity", "sum"),
            inventory_value=("inventory_value", "sum")
        )
        .reset_index()
    ) if not filtered_inventory.empty else pd.DataFrame(
        columns=["marketplace", "units_remaining", "inventory_value"]
    )

    cashflow_summary = cashflow_summary.merge(inventory_market_summary, on="marketplace", how="outer")
    for col in ["orders", "units", "revenue", "expected_cash", "units_remaining", "inventory_value"]:
        cashflow_summary[col] = pd.to_numeric(cashflow_summary[col], errors="coerce").fillna(0)

    # Alerts summary
    alerts_base = inventory_summary.merge(orders_summary, on=["marketplace", "sku"], how="outer")
    for col in ["units_received", "units_remaining", "inventory_value", "units_sold", "revenue", "net_amount"]:
        alerts_base[col] = pd.to_numeric(alerts_base[col], errors="coerce").fillna(0)
    alerts_base = alerts_base.merge(filtered_cogs, on=["marketplace", "sku"], how="left")
    alerts_base["cogs"] = pd.to_numeric(alerts_base["cogs"], errors="coerce").fillna(0)
    alerts_base["profit"] = alerts_base["net_amount"] - alerts_base["cogs"]

    low_stock_df = alerts_base[(alerts_base["units_remaining"] > 0) & (alerts_base["units_remaining"] <= 5)].copy()
    negative_profit_df = alerts_base[alerts_base["profit"] < 0].copy()
    slow_moving_df = alerts_base[
        (alerts_base["units_remaining"] > 0) & (alerts_base["units_sold"] <= 1)
    ].copy()

    st.markdown("### Export Preview")
    c1, c2, c3 = st.columns(3)
    c1.metric("Profit Rows", len(profit_df))
    c2.metric("Cashflow Rows", len(cashflow_summary))
    c3.metric("Detailed Orders", len(filtered_orders))

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        export_profit = profit_df.copy()
        for col in ["revenue", "net_amount", "cogs", "gross_profit", "net_profit", "margin_pct"]:
            export_profit[col] = pd.to_numeric(export_profit[col], errors="coerce").fillna(0).round(2)
        export_profit.to_excel(writer, sheet_name="Profit Summary", index=False)

        export_cashflow = cashflow_summary.copy()
        for col in ["revenue", "expected_cash", "inventory_value"]:
            export_cashflow[col] = pd.to_numeric(export_cashflow[col], errors="coerce").fillna(0).round(2)
        export_cashflow.to_excel(writer, sheet_name="Cashflow Summary", index=False)

        export_low_stock = low_stock_df.copy()
        if not export_low_stock.empty:
            export_low_stock["inventory_value"] = export_low_stock["inventory_value"].round(2)
        export_low_stock.to_excel(writer, sheet_name="Low Stock", index=False)

        export_negative = negative_profit_df.copy()
        if not export_negative.empty:
            for col in ["net_amount", "cogs", "profit"]:
                export_negative[col] = export_negative[col].round(2)
        export_negative.to_excel(writer, sheet_name="Negative Profit", index=False)

        export_slow = slow_moving_df.copy()
        if not export_slow.empty:
            export_slow["inventory_value"] = export_slow["inventory_value"].round(2)
        export_slow.to_excel(writer, sheet_name="Slow Moving", index=False)

        export_orders = filtered_orders.copy()
        if not export_orders.empty:
            export_orders["date"] = export_orders["date"].dt.strftime("%Y-%m-%d")
            for col in ["revenue", "net_amount", "effective_net"]:
                export_orders[col] = export_orders[col].round(2)
        export_orders.to_excel(writer, sheet_name="Detailed Orders", index=False)

    output.seek(0)

    file_name = "global_export.xlsx"
    if marketplace_filter != "All":
        safe_market = marketplace_filter.replace(" ", "_")
        file_name = f"global_export_{safe_market}.xlsx"

    st.download_button(
        label="Download Global Excel",
        data=output,
        file_name=file_name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )