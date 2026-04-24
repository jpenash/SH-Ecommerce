import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_cashflow_dashboard():
    st.subheader("Cashflow Dashboard")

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
            remaining_quantity,
            cost_per_unit
        FROM inventory_receipts
    """)

    amazon_fin_query = text("""
        SELECT
            transaction_date,
            total_amount
        FROM amazon_financial_transactions
    """)

    temu_fin_query = text("""
        SELECT
            payment_date,
            total_amount
        FROM temu_payment_transactions
    """)

    ml_fin_query = text("""
        SELECT
            transaction_date,
            amount
        FROM mercadolibre_financial_transactions
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)
        inventory_df = pd.read_sql(inventory_query, conn)

        try:
            amazon_fin_df = pd.read_sql(amazon_fin_query, conn)
        except Exception:
            amazon_fin_df = pd.DataFrame(columns=["transaction_date", "total_amount"])

        try:
            temu_fin_df = pd.read_sql(temu_fin_query, conn)
        except Exception:
            temu_fin_df = pd.DataFrame(columns=["payment_date", "total_amount"])

        try:
            ml_fin_df = pd.read_sql(ml_fin_query, conn)
        except Exception:
            ml_fin_df = pd.DataFrame(columns=["transaction_date", "amount"])

    if orders_df.empty and inventory_df.empty:
        st.warning("No cashflow data found.")
        return

    # -------------------------
    # CLEAN ORDERS
    # -------------------------
    if orders_df.empty:
        orders_df = pd.DataFrame(
            columns=["date", "marketplace", "order_id", "sku", "units", "revenue", "net_amount", "status"]
        )

    orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")
    orders_df["marketplace"] = orders_df["marketplace"].fillna("").astype(str).str.strip()
    orders_df["sku"] = orders_df["sku"].fillna("").astype(str).str.strip()

    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)

    orders_df["expected_cash"] = orders_df["net_amount"]
    orders_df.loc[orders_df["expected_cash"] == 0, "expected_cash"] = orders_df["revenue"]

    orders_df = orders_df[orders_df["marketplace"] != ""]

    # -------------------------
    # CLEAN INVENTORY
    # -------------------------
    if inventory_df.empty:
        inventory_df = pd.DataFrame(
            columns=["marketplace", "sku", "remaining_quantity", "cost_per_unit"]
        )

    inventory_df["marketplace"] = inventory_df["marketplace"].fillna("").astype(str).str.strip()
    inventory_df["sku"] = inventory_df["sku"].fillna("").astype(str).str.strip()
    inventory_df["remaining_quantity"] = pd.to_numeric(inventory_df["remaining_quantity"], errors="coerce").fillna(0)
    inventory_df["cost_per_unit"] = pd.to_numeric(inventory_df["cost_per_unit"], errors="coerce").fillna(0)
    inventory_df["inventory_value"] = inventory_df["remaining_quantity"] * inventory_df["cost_per_unit"]

    inventory_df = inventory_df[inventory_df["marketplace"] != ""]

    # -------------------------
    # CLEAN FINANCIALS
    # -------------------------
    if not amazon_fin_df.empty:
        amazon_fin_df["transaction_date"] = pd.to_datetime(amazon_fin_df["transaction_date"], errors="coerce")
        amazon_fin_df["total_amount"] = pd.to_numeric(amazon_fin_df["total_amount"], errors="coerce").fillna(0)

    if not temu_fin_df.empty:
        temu_fin_df["payment_date"] = pd.to_datetime(temu_fin_df["payment_date"], errors="coerce")
        temu_fin_df["total_amount"] = pd.to_numeric(temu_fin_df["total_amount"], errors="coerce").fillna(0)

    if not ml_fin_df.empty:
        ml_fin_df["transaction_date"] = pd.to_datetime(ml_fin_df["transaction_date"], errors="coerce")
        ml_fin_df["amount"] = pd.to_numeric(ml_fin_df["amount"], errors="coerce").fillna(0)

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
    filtered_amazon_fin = amazon_fin_df.copy()
    filtered_temu_fin = temu_fin_df.copy()
    filtered_ml_fin = ml_fin_df.copy()

    if start_date is not None and end_date is not None:
        filtered_orders = filtered_orders[
            (filtered_orders["date"].dt.normalize() >= start_date) &
            (filtered_orders["date"].dt.normalize() <= end_date)
        ]

        if not filtered_amazon_fin.empty:
            filtered_amazon_fin = filtered_amazon_fin[
                (filtered_amazon_fin["transaction_date"].dt.normalize() >= start_date) &
                (filtered_amazon_fin["transaction_date"].dt.normalize() <= end_date)
            ]

        if not filtered_temu_fin.empty:
            filtered_temu_fin = filtered_temu_fin[
                (filtered_temu_fin["payment_date"].dt.normalize() >= start_date) &
                (filtered_temu_fin["payment_date"].dt.normalize() <= end_date)
            ]

        if not filtered_ml_fin.empty:
            filtered_ml_fin = filtered_ml_fin[
                (filtered_ml_fin["transaction_date"].dt.normalize() >= start_date) &
                (filtered_ml_fin["transaction_date"].dt.normalize() <= end_date)
            ]

    if marketplace_filter != "All":
        filtered_orders = filtered_orders[filtered_orders["marketplace"] == marketplace_filter]
        filtered_inventory = filtered_inventory[filtered_inventory["marketplace"] == marketplace_filter]

        if marketplace_filter != "Amazon":
            filtered_amazon_fin = pd.DataFrame(columns=["transaction_date", "total_amount"])

        if marketplace_filter != "Temu":
            filtered_temu_fin = pd.DataFrame(columns=["payment_date", "total_amount"])

        if marketplace_filter != "Mercado Libre":
            filtered_ml_fin = pd.DataFrame(columns=["transaction_date", "amount"])

    # -------------------------
    # CASH RECEIVED
    # -------------------------
    amazon_cash = filtered_amazon_fin["total_amount"].sum() if not filtered_amazon_fin.empty else 0
    temu_cash = filtered_temu_fin["total_amount"].sum() if not filtered_temu_fin.empty else 0
    ml_cash = filtered_ml_fin["amount"].sum() if not filtered_ml_fin.empty else 0

    cash_df = pd.DataFrame([
        {"marketplace": "Amazon", "cash_received": amazon_cash},
        {"marketplace": "Temu", "cash_received": temu_cash},
        {"marketplace": "Mercado Libre", "cash_received": ml_cash},
    ])

    if marketplace_filter != "All":
        cash_df = cash_df[cash_df["marketplace"] == marketplace_filter]

    # -------------------------
    # EXPECTED CASH BY MARKETPLACE
    # -------------------------
    if filtered_orders.empty:
        expected_df = pd.DataFrame(columns=["marketplace", "orders", "units", "revenue", "expected_cash"])
    else:
        expected_df = (
            filtered_orders.groupby("marketplace", dropna=False)
            .agg(
                orders=("order_id", "nunique"),
                units=("units", "sum"),
                revenue=("revenue", "sum"),
                expected_cash=("expected_cash", "sum")
            )
            .reset_index()
        )

    # -------------------------
    # INVENTORY BY MARKETPLACE
    # -------------------------
    if filtered_inventory.empty:
        inv_df = pd.DataFrame(columns=["marketplace", "units_remaining", "inventory_value"])
    else:
        inv_df = (
            filtered_inventory.groupby("marketplace", dropna=False)
            .agg(
                units_remaining=("remaining_quantity", "sum"),
                inventory_value=("inventory_value", "sum")
            )
            .reset_index()
        )

    # -------------------------
    # MERGE EVERYTHING
    # -------------------------
    summary = expected_df.merge(cash_df, on="marketplace", how="outer")
    summary = summary.merge(inv_df, on="marketplace", how="outer")

    for col in [
        "orders",
        "units",
        "revenue",
        "expected_cash",
        "cash_received",
        "units_remaining",
        "inventory_value"
    ]:
        summary[col] = pd.to_numeric(summary[col], errors="coerce").fillna(0)

    summary["receivables_estimated"] = summary["expected_cash"] - summary["cash_received"]
    summary.loc[summary["receivables_estimated"] < 0, "receivables_estimated"] = 0

    summary["business_value"] = (
        summary["cash_received"] +
        summary["receivables_estimated"] +
        summary["inventory_value"]
    )

    summary = summary.sort_values("business_value", ascending=False).reset_index(drop=True)

    # -------------------------
    # GLOBAL KPIS
    # -------------------------
    total_cash_received = summary["cash_received"].sum()
    total_receivables = summary["receivables_estimated"].sum()
    total_inventory_value = summary["inventory_value"].sum()
    total_business_value = summary["business_value"].sum()

    colA, colB, colC, colD = st.columns(4)
    colA.metric("Cash Received", f"${total_cash_received:,.2f}")
    colB.metric("Receivables", f"${total_receivables:,.2f}")
    colC.metric("Inventory Value", f"${total_inventory_value:,.2f}")
    colD.metric("Business Value", f"${total_business_value:,.2f}")

    st.divider()

    # -------------------------
    # SUMMARY BY MARKETPLACE
    # -------------------------
    st.subheader("Cashflow by Marketplace")

    display_summary = summary.copy()
    for col in [
        "revenue",
        "expected_cash",
        "cash_received",
        "receivables_estimated",
        "inventory_value",
        "business_value"
    ]:
        display_summary[col] = display_summary[col].round(2)

    st.dataframe(
        display_summary[
            [
                "marketplace",
                "orders",
                "units",
                "revenue",
                "expected_cash",
                "cash_received",
                "receivables_estimated",
                "units_remaining",
                "inventory_value",
                "business_value"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    # -------------------------
    # INVENTORY DETAIL BY MARKETPLACE
    # -------------------------
    st.subheader("Inventory Value Detail")

    if filtered_inventory.empty:
        st.info("No inventory data found.")
    else:
        inv_detail = (
            filtered_inventory.groupby(["marketplace", "sku"], dropna=False)
            .agg(
                units_remaining=("remaining_quantity", "sum"),
                inventory_value=("inventory_value", "sum")
            )
            .reset_index()
            .sort_values(["marketplace", "inventory_value"], ascending=[True, False])
        )

        inv_detail["inventory_value"] = inv_detail["inventory_value"].round(2)

        st.dataframe(inv_detail, use_container_width=True, hide_index=True)