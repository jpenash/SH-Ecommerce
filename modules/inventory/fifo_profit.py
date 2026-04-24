import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def safe_int(value):
    try:
        if pd.isna(value):
            return 0
        return int(float(value))
    except Exception:
        return 0


def safe_float(value):
    try:
        if pd.isna(value):
            return 0.0
        return float(value)
    except Exception:
        return 0.0


def show_fifo_profit():
    st.subheader("FIFO Profit Engine")

    marketplace_filter = st.selectbox(
        "Marketplace Filter",
        ["All", "Amazon", "Mercado Libre", "eBay", "Temu", "Walmart", "Other"],
        index=0,
        key="fifo_marketplace_filter"
    )

    selected_marketplace = None if marketplace_filter == "All" else marketplace_filter

    source_type = st.selectbox(
        "Source Type",
        ["orders", "amazon_sales_adjusted"],
        index=0 if selected_marketplace != "Amazon" else 1,
        key="fifo_source_type"
    )

    if st.button("Run FIFO Allocation"):
        result = run_fifo_allocation_core(
            marketplace_filter=selected_marketplace,
            source_type=source_type
        )
        st.success(
            f"FIFO allocation finished. "
            f"Allocated: {result['allocated_orders']} | "
            f"Skipped: {result['skipped_orders']} | "
            f"Partial: {result['partial_orders']} | "
            f"No stock: {result['no_stock_orders']} | "
            f"Allocated cost: {result['allocated_cost']:.2f}"
        )

    st.divider()
    show_fifo_profit_report(
        marketplace_filter=selected_marketplace,
        source_type=source_type
    )


def run_fifo_allocation_core(marketplace_filter=None, source_type="orders"):
    if source_type == "amazon_sales_adjusted":
        orders_query = """
            SELECT
                id,
                report_date_to AS date,
                'Amazon' AS marketplace,
                report_label AS order_id,
                matched_sku AS sku,
                adjusted_units AS units,
                adjusted_revenue AS revenue
            FROM amazon_sales_adjusted
            WHERE COALESCE(matched_sku, '') <> ''
        """
        params = {}
        if marketplace_filter:
            orders_query += " AND 'Amazon' = :marketplace"
            params["marketplace"] = marketplace_filter

        orders_query += " ORDER BY report_date_to ASC, id ASC"

    else:
        orders_query = """
            SELECT id, date, marketplace, order_id, sku, units, revenue
            FROM orders
        """

        params = {}
        if marketplace_filter:
            orders_query += " WHERE marketplace = :marketplace"
            params["marketplace"] = marketplace_filter

        orders_query += " ORDER BY date ASC, id ASC"

    receipts_query = text("""
        SELECT
            id,
            sku,
            quantity,
            remaining_quantity,
            cost_per_unit,
            received_date,
            receipt_status,
            marketplace
        FROM inventory_receipts
        WHERE remaining_quantity > 0
          AND LOWER(COALESCE(receipt_status, '')) = 'received'
        ORDER BY received_date ASC NULLS LAST, id ASC
    """)

    check_allocation_query = text("""
        SELECT 1
        FROM inventory_allocations
        WHERE marketplace = :marketplace
          AND order_id = :order_id
          AND sku = :sku
        LIMIT 1
    """)

    insert_allocation_query = text("""
        INSERT INTO inventory_allocations
        (
            marketplace,
            order_id,
            sku,
            receipt_id,
            quantity_allocated,
            cost_per_unit,
            allocation_date
        )
        VALUES
        (
            :marketplace,
            :order_id,
            :sku,
            :receipt_id,
            :quantity_allocated,
            :cost_per_unit,
            :allocation_date
        )
    """)

    update_receipt_query = text("""
        UPDATE inventory_receipts
        SET remaining_quantity = :remaining_quantity
        WHERE id = :receipt_id
    """)

    with engine.begin() as conn:
        orders = pd.read_sql(text(orders_query), conn, params=params)
        receipts = pd.read_sql(receipts_query, conn)

        if orders.empty:
            return {
                "allocated_orders": 0,
                "skipped_orders": 0,
                "partial_orders": 0,
                "no_stock_orders": 0,
                "allocated_cost": 0.0
            }

        if receipts.empty:
            return {
                "allocated_orders": 0,
                "skipped_orders": 0,
                "partial_orders": 0,
                "no_stock_orders": len(orders),
                "allocated_cost": 0.0
            }

        # -------------------------
        # CLEAN ORDERS
        # -------------------------
        orders["marketplace"] = orders["marketplace"].apply(clean_text)
        orders["order_id"] = orders["order_id"].apply(clean_text)
        orders["sku"] = orders["sku"].apply(clean_text)
        orders["units"] = orders["units"].apply(safe_float)
        orders["date"] = pd.to_datetime(orders["date"], errors="coerce")

        # -------------------------
        # CLEAN RECEIPTS
        # -------------------------
        receipts["sku"] = receipts["sku"].apply(clean_text)
        receipts["marketplace"] = receipts["marketplace"].apply(clean_text)
        receipts["remaining_quantity"] = receipts["remaining_quantity"].apply(safe_float)
        receipts["cost_per_unit"] = receipts["cost_per_unit"].apply(safe_float)
        receipts["received_date"] = pd.to_datetime(receipts["received_date"], errors="coerce")

        if marketplace_filter:
            receipts = receipts[receipts["marketplace"] == marketplace_filter].copy()

        # -------------------------
        # BUILD FIFO MAP BY SKU
        # -------------------------
        receipts_by_sku = {}

        for _, row in receipts.iterrows():
            sku = row["sku"]
            if not sku:
                continue

            if sku not in receipts_by_sku:
                receipts_by_sku[sku] = []

            receipts_by_sku[sku].append({
                "id": row["id"],
                "remaining_quantity": row["remaining_quantity"],
                "cost_per_unit": row["cost_per_unit"],
                "received_date": row["received_date"]
            })

        allocated_orders = 0
        skipped_orders = 0
        partial_orders = 0
        no_stock_orders = 0
        allocated_cost = 0.0

        # -------------------------
        # FIFO ALLOCATION
        # -------------------------
        for _, order in orders.iterrows():
            marketplace = order["marketplace"]
            order_id = order["order_id"]
            sku = order["sku"]
            units = safe_float(order["units"])
            order_date = order["date"]

            if not order_id or not sku or units <= 0:
                skipped_orders += 1
                continue

            # IMPORTANT:
            # For amazon_sales_adjusted we should NOT skip by (marketplace, order_id, sku),
            # because many rows share the same report_label and that blocks valid allocations.
            if source_type != "amazon_sales_adjusted":
                existing = conn.execute(
                    check_allocation_query,
                    {
                        "marketplace": marketplace,
                        "order_id": order_id,
                        "sku": sku
                    }
                ).fetchone()

                if existing:
                    skipped_orders += 1
                    continue

            if sku not in receipts_by_sku:
                no_stock_orders += 1
                continue

            qty_to_allocate = units
            sku_receipts = receipts_by_sku[sku]
            allocated_any = False

            for receipt in sku_receipts:
                if qty_to_allocate <= 0:
                    break

                available = safe_float(receipt["remaining_quantity"])
                if available <= 0:
                    continue

                allocate_qty = min(qty_to_allocate, available)
                allocation_date = order_date if pd.notna(order_date) else pd.Timestamp.now()

                conn.execute(
                    insert_allocation_query,
                    {
                        "marketplace": marketplace,
                        "order_id": order_id,
                        "sku": sku,
                        "receipt_id": receipt["id"],
                        "quantity_allocated": allocate_qty,
                        "cost_per_unit": receipt["cost_per_unit"],
                        "allocation_date": allocation_date
                    }
                )

                new_remaining = available - allocate_qty

                conn.execute(
                    update_receipt_query,
                    {
                        "remaining_quantity": new_remaining,
                        "receipt_id": receipt["id"]
                    }
                )

                receipt["remaining_quantity"] = new_remaining
                qty_to_allocate -= allocate_qty
                allocated_any = True
                allocated_cost += allocate_qty * safe_float(receipt["cost_per_unit"])

            if qty_to_allocate <= 0.000001:
                allocated_orders += 1
            else:
                if allocated_any:
                    partial_orders += 1
                else:
                    no_stock_orders += 1

        return {
            "allocated_orders": allocated_orders,
            "skipped_orders": skipped_orders,
            "partial_orders": partial_orders,
            "no_stock_orders": no_stock_orders,
            "allocated_cost": allocated_cost
        }


def show_fifo_profit_report(marketplace_filter=None, source_type="orders"):
    if source_type == "amazon_sales_adjusted":
        query = """
            SELECT
                s.marketplace,
                s.sku,
                SUM(s.units) AS units_sold,
                SUM(s.revenue) AS revenue,
                COALESCE(SUM(a.quantity_allocated * a.cost_per_unit), 0) AS cogs
            FROM (
                SELECT
                    'Amazon' AS marketplace,
                    report_label AS order_id,
                    matched_sku AS sku,
                    adjusted_units AS units,
                    adjusted_revenue AS revenue
                FROM amazon_sales_adjusted
                WHERE COALESCE(matched_sku, '') <> ''
            ) s
            LEFT JOIN inventory_allocations a
              ON s.marketplace = a.marketplace
             AND s.order_id = a.order_id
             AND s.sku = a.sku
        """

        params = {}

        if marketplace_filter:
            query += " WHERE s.marketplace = :marketplace"
            params["marketplace"] = marketplace_filter

        query += """
            GROUP BY s.marketplace, s.sku
            ORDER BY revenue DESC
        """

    else:
        query = """
            SELECT
                o.marketplace,
                o.sku,
                SUM(o.units) AS units_sold,
                SUM(o.revenue) AS revenue,
                COALESCE(SUM(a.quantity_allocated * a.cost_per_unit), 0) AS cogs
            FROM orders o
            LEFT JOIN inventory_allocations a
              ON o.marketplace = a.marketplace
             AND o.order_id = a.order_id
             AND o.sku = a.sku
        """

        params = {}

        if marketplace_filter:
            query += " WHERE o.marketplace = :marketplace"
            params["marketplace"] = marketplace_filter

        query += """
            GROUP BY o.marketplace, o.sku
            ORDER BY revenue DESC
        """

    with engine.connect() as conn:
        df = pd.read_sql(text(query), conn, params=params)

    if df.empty:
        st.info("No FIFO profit data available yet.")
        return

    df["units_sold"] = pd.to_numeric(df["units_sold"], errors="coerce").fillna(0)
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)
    df["cogs"] = pd.to_numeric(df["cogs"], errors="coerce").fillna(0)

    df["gross_profit"] = df["revenue"] - df["cogs"]
    df["margin_pct"] = df.apply(
        lambda row: (row["gross_profit"] / row["revenue"] * 100) if row["revenue"] > 0 else 0,
        axis=1
    )

    total_revenue = df["revenue"].sum()
    total_cogs = df["cogs"].sum()
    total_profit = df["gross_profit"].sum()

    col1, col2, col3 = st.columns(3)
    col1.metric("Revenue", f"${total_revenue:,.2f}")
    col2.metric("COGS", f"${total_cogs:,.2f}")
    col3.metric("Gross Profit", f"${total_profit:,.2f}")

    st.divider()
    st.subheader("FIFO Profit by SKU")

    display_df = df.copy()
    display_df["units_sold"] = display_df["units_sold"].round(2)
    display_df["revenue"] = display_df["revenue"].round(2)
    display_df["cogs"] = display_df["cogs"].round(2)
    display_df["gross_profit"] = display_df["gross_profit"].round(2)
    display_df["margin_pct"] = display_df["margin_pct"].round(2)

    st.dataframe(display_df, use_container_width=True, hide_index=True)