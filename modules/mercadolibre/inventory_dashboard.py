import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_mercadolibre_inventory_dashboard():
    st.subheader("Mercado Libre Inventory Dashboard")

    inventory_query = text("""
        SELECT
            sku,
            receipt_status,
            quantity,
            cost_per_unit
        FROM inventory_receipts
        WHERE marketplace = 'Mercado Libre'
    """)

    sales_query = text("""
        SELECT
            sku,
            SUM(units) AS total_sold
        FROM orders
        WHERE marketplace = 'Mercado Libre'
        GROUP BY sku
    """)

    with engine.connect() as conn:
        inventory_df = pd.read_sql(inventory_query, conn)
        sales_df = pd.read_sql(sales_query, conn)

    if inventory_df.empty:
        st.warning("No Mercado Libre inventory data found.")
        return

    # -------------------------
    # CLEAN
    # -------------------------
    inventory_df["sku"] = inventory_df["sku"].fillna("").astype(str).str.strip()
    inventory_df["receipt_status"] = inventory_df["receipt_status"].fillna("").astype(str).str.strip().str.lower()
    inventory_df["quantity"] = pd.to_numeric(inventory_df["quantity"], errors="coerce").fillna(0)
    inventory_df["cost_per_unit"] = pd.to_numeric(inventory_df["cost_per_unit"], errors="coerce").fillna(0)

    if sales_df.empty:
        sales_df = pd.DataFrame(columns=["sku", "total_sold"])
    else:
        sales_df["sku"] = sales_df["sku"].fillna("").astype(str).str.strip()
        sales_df["total_sold"] = pd.to_numeric(sales_df["total_sold"], errors="coerce").fillna(0)

    # -------------------------
    # SPLIT RECEIVED / NOT RECEIVED
    # -------------------------
    inventory_df["sent_units"] = inventory_df["quantity"]

    inventory_df["received_units"] = inventory_df.apply(
        lambda row: row["quantity"] if row["receipt_status"] == "received" else 0,
        axis=1
    )

    inventory_df["not_received_units"] = inventory_df.apply(
        lambda row: row["quantity"] if row["receipt_status"] != "received" else 0,
        axis=1
    )

    inventory_df["received_inventory_cost"] = inventory_df["received_units"] * inventory_df["cost_per_unit"]

    # -------------------------
    # INVENTORY SUMMARY
    # -------------------------
    inventory_summary = (
        inventory_df.groupby("sku", dropna=False)
        .agg(
            total_sent=("sent_units", "sum"),
            total_received=("received_units", "sum"),
            total_not_received=("not_received_units", "sum"),
            total_received_inventory_cost=("received_inventory_cost", "sum")
        )
        .reset_index()
    )

    # -------------------------
    # MERGE SALES
    # -------------------------
    df = inventory_summary.merge(sales_df, on="sku", how="left")
    df["total_sold"] = df["total_sold"].fillna(0)

    # Remaining = received - sold
    df["remaining_units"] = df["total_received"] - df["total_sold"]

    # Evitar negativos visuales raros
    df.loc[df["remaining_units"] < 0, "remaining_units"] = 0

    # Costo promedio solo sobre recibido
    df["avg_cost_received"] = df.apply(
        lambda row: (row["total_received_inventory_cost"] / row["total_received"])
        if row["total_received"] > 0 else 0,
        axis=1
    )

    # Valor restante solo sobre recibido
    df["remaining_inventory_value"] = df["remaining_units"] * df["avg_cost_received"]

    df = df.sort_values("remaining_inventory_value", ascending=False).reset_index(drop=True)

    # -------------------------
    # KPIs
    # -------------------------
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Total Sent", int(df["total_sent"].sum()))
    col2.metric("Total Received", int(df["total_received"].sum()))
    col3.metric("Total Not Received", int(df["total_not_received"].sum()))
    col4.metric("Total Sold", int(df["total_sold"].sum()))
    col5.metric("Remaining Units", int(df["remaining_units"].sum()))

    st.divider()

    col6, col7 = st.columns(2)
    col6.metric("Received Inventory Cost", f"${df['total_received_inventory_cost'].sum():,.2f}")
    col7.metric("Remaining Inventory Value", f"${df['remaining_inventory_value'].sum():,.2f}")

    st.divider()

    # -------------------------
    # TABLE
    # -------------------------
    st.subheader("Inventory by SKU")

    display_df = df.copy()

    numeric_cols = [
        "total_sent",
        "total_received",
        "total_not_received",
        "total_sold",
        "remaining_units",
        "avg_cost_received",
        "total_received_inventory_cost",
        "remaining_inventory_value"
    ]

    for col in numeric_cols:
        display_df[col] = pd.to_numeric(display_df[col], errors="coerce").fillna(0).round(2)

    st.dataframe(
        display_df[
            [
                "sku",
                "total_sent",
                "total_received",
                "total_not_received",
                "total_sold",
                "remaining_units",
                "avg_cost_received",
                "total_received_inventory_cost",
                "remaining_inventory_value"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )