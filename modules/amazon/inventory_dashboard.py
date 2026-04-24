import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_amazon_inventory_dashboard():
    st.subheader("Amazon Inventory Dashboard")

    orders_query = text("""
        SELECT
            date,
            order_id,
            sku,
            units,
            revenue
        FROM orders
        WHERE marketplace = 'Amazon'
    """)

    receipts_query = text("""
        SELECT
            sku,
            quantity,
            remaining_quantity,
            cost_per_unit,
            received_date,
            marketplace
        FROM inventory_receipts
        WHERE marketplace = 'Amazon'
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)
        receipts_df = pd.read_sql(receipts_query, conn)

    if orders_df.empty and receipts_df.empty:
        st.warning("No Amazon order or inventory data found.")
        return

    # ----------------------------
    # Orders
    # ----------------------------
    if not orders_df.empty:
        orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")
        orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
        orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
        orders_df["sku"] = orders_df["sku"].astype(str).str.strip()

        today = pd.Timestamp.today().normalize()
        today_orders = orders_df[
            orders_df["date"].dt.normalize() == today
        ].copy()

        today_revenue = float(today_orders["revenue"].sum())
        today_units = int(today_orders["units"].sum())
        today_order_count = int(today_orders["order_id"].nunique())
    else:
        today_orders = pd.DataFrame(columns=["date", "order_id", "sku", "units", "revenue"])
        today_revenue = 0.0
        today_units = 0
        today_order_count = 0

    # ----------------------------
    # Inventory Receipts
    # ----------------------------
    if not receipts_df.empty:
        receipts_df["sku"] = receipts_df["sku"].astype(str).str.strip()
        receipts_df["quantity"] = pd.to_numeric(receipts_df["quantity"], errors="coerce").fillna(0)
        receipts_df["remaining_quantity"] = pd.to_numeric(receipts_df["remaining_quantity"], errors="coerce").fillna(0)
        receipts_df["cost_per_unit"] = pd.to_numeric(receipts_df["cost_per_unit"], errors="coerce").fillna(0)
        receipts_df["received_date"] = pd.to_datetime(receipts_df["received_date"], errors="coerce")

        receipts_df["inventory_value"] = receipts_df["remaining_quantity"] * receipts_df["cost_per_unit"]

        inventory_summary = (
            receipts_df.groupby("sku", dropna=False)
            .agg(
                units_received=("quantity", "sum"),
                units_remaining=("remaining_quantity", "sum"),
                avg_cost=("cost_per_unit", "mean"),
                inventory_value=("inventory_value", "sum"),
                last_received_date=("received_date", "max")
            )
            .reset_index()
        )

        inventory_summary["avg_cost"] = inventory_summary["avg_cost"].round(2)
        inventory_summary["inventory_value"] = inventory_summary["inventory_value"].round(2)
        inventory_summary["last_received_date"] = pd.to_datetime(
            inventory_summary["last_received_date"], errors="coerce"
        ).dt.strftime("%Y-%m-%d")

        total_units_remaining = int(inventory_summary["units_remaining"].sum())
        total_inventory_value = float(inventory_summary["inventory_value"].sum())
    else:
        inventory_summary = pd.DataFrame(
            columns=[
                "sku",
                "units_received",
                "units_remaining",
                "avg_cost",
                "inventory_value",
                "last_received_date"
            ]
        )
        total_units_remaining = 0
        total_inventory_value = 0.0

    # ----------------------------
    # Metrics
    # ----------------------------
    col1, col2, col3 = st.columns(3)
    col1.metric("Today's Revenue", f"${today_revenue:,.2f}")
    col2.metric("Today's Orders", today_order_count)
    col3.metric("Today's Units Sold", today_units)

    col4, col5 = st.columns(2)
    col4.metric("Units Remaining", total_units_remaining)
    col5.metric("Inventory Value", f"${total_inventory_value:,.2f}")

    st.divider()

    # ----------------------------
    # Top SKUs sold today
    # ----------------------------
    st.subheader("Top SKUs Sold Today")
    if today_orders.empty:
        st.info("No Amazon orders found for today.")
    else:
        top_today = (
            today_orders.groupby("sku", dropna=False)
            .agg(
                units_sold=("units", "sum"),
                revenue=("revenue", "sum"),
                orders=("order_id", "nunique")
            )
            .reset_index()
            .sort_values("revenue", ascending=False)
        )

        top_today["revenue"] = top_today["revenue"].round(2)

        st.dataframe(
            top_today,
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # ----------------------------
    # Current inventory by SKU
    # ----------------------------
    st.subheader("Current Amazon Inventory by SKU")
    if inventory_summary.empty:
        st.info("No Amazon inventory receipts found.")
    else:
        st.dataframe(
            inventory_summary.sort_values(
                ["inventory_value", "units_remaining"],
                ascending=[False, False]
            ),
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # ----------------------------
    # Today's orders
    # ----------------------------
    st.subheader("Today's Amazon Orders")
    if today_orders.empty:
        st.info("No Amazon orders found for today.")
    else:
        display_df = today_orders.copy()
        display_df["date"] = display_df["date"].dt.strftime("%Y-%m-%d")
        display_df["revenue"] = display_df["revenue"].round(2)

        st.dataframe(
            display_df[["date", "order_id", "sku", "units", "revenue"]],
            use_container_width=True,
            hide_index=True
        )