import streamlit as st
import pandas as pd
from db import engine


def clean_text(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def show_inventory_stock():
    st.subheader("Inventory Stock Overview")

    receipts = pd.read_sql(
        """
        SELECT
            sku,
            quantity,
            remaining_quantity,
            cost_per_unit,
            marketplace,
            received_date,
            invoice_number,
            receipt_status,
            sent_date,
            description,
            not_received_reason
        FROM inventory_receipts
        """,
        engine
    )

    orders_ml = pd.read_sql(
        """
        SELECT
            sku,
            units,
            marketplace
        FROM orders
        """,
        engine
    )

    amazon_adjusted = pd.read_sql(
        """
        SELECT
            normalized_sku AS sku,
            adjusted_units AS units,
            'Amazon' AS marketplace
        FROM amazon_sales_adjusted
        """,
        engine
    )

    if receipts.empty:
        st.warning("No inventory receipts found.")
        return

    # -------------------------
    # CLEAN RECEIPTS
    # -------------------------
    text_cols_receipts = [
        "sku",
        "marketplace",
        "invoice_number",
        "receipt_status",
        "description",
        "not_received_reason"
    ]

    for col in text_cols_receipts:
        if col in receipts.columns:
            receipts[col] = receipts[col].apply(clean_text)

    receipts["quantity"] = pd.to_numeric(receipts["quantity"], errors="coerce").fillna(0)
    receipts["remaining_quantity"] = pd.to_numeric(receipts["remaining_quantity"], errors="coerce").fillna(0)
    receipts["cost_per_unit"] = pd.to_numeric(receipts["cost_per_unit"], errors="coerce").fillna(0)

    receipts["received_date"] = pd.to_datetime(receipts["received_date"], errors="coerce")
    receipts["sent_date"] = pd.to_datetime(receipts["sent_date"], errors="coerce")

    # -------------------------
    # CLEAN SALES SOURCES
    # -------------------------
    if not orders_ml.empty:
        orders_ml["sku"] = orders_ml["sku"].apply(clean_text)
        orders_ml["marketplace"] = orders_ml["marketplace"].apply(clean_text)
        orders_ml["units"] = pd.to_numeric(orders_ml["units"], errors="coerce").fillna(0)
    else:
        orders_ml = pd.DataFrame(columns=["sku", "units", "marketplace"])

    if not amazon_adjusted.empty:
        amazon_adjusted["sku"] = amazon_adjusted["sku"].apply(clean_text)
        amazon_adjusted["marketplace"] = amazon_adjusted["marketplace"].apply(clean_text)
        amazon_adjusted["units"] = pd.to_numeric(amazon_adjusted["units"], errors="coerce").fillna(0)
    else:
        amazon_adjusted = pd.DataFrame(columns=["sku", "units", "marketplace"])

    sales = pd.concat([orders_ml, amazon_adjusted], ignore_index=True)

    # -------------------------
    # FILTERS
    # -------------------------
    st.markdown("### Filters")

    col1, col2 = st.columns(2)

    with col1:
        marketplace_options = ["All"] + sorted(
            [x for x in receipts["marketplace"].dropna().astype(str).unique().tolist() if x.strip()]
        )
        marketplace_filter = st.selectbox("Marketplace", marketplace_options)

    with col2:
        sku_filter = st.text_input("SKU")

    filtered_receipts = receipts.copy()
    filtered_sales = sales.copy()

    if marketplace_filter != "All":
        filtered_receipts = filtered_receipts[filtered_receipts["marketplace"] == marketplace_filter]
        filtered_sales = filtered_sales[filtered_sales["marketplace"] == marketplace_filter]

    if sku_filter:
        filtered_receipts = filtered_receipts[
            filtered_receipts["sku"].str.contains(sku_filter, case=False, na=False)
        ]
        filtered_sales = filtered_sales[
            filtered_sales["sku"].str.contains(sku_filter, case=False, na=False)
        ]

    if filtered_receipts.empty:
        st.warning("No inventory data found for selected filters.")
        return

    # -------------------------
    # SPLIT RECEIVED / NOT RECEIVED
    # -------------------------
    received_receipts = filtered_receipts[
        filtered_receipts["receipt_status"].str.lower() == "received"
    ].copy()

    transit_receipts = filtered_receipts[
        filtered_receipts["receipt_status"].str.lower() != "received"
    ].copy()

    # -------------------------
    # AVAILABLE STOCK SUMMARY
    # -------------------------
    if received_receipts.empty:
        stock_summary = pd.DataFrame(
            columns=[
                "sku",
                "description",
                "total_received",
                "total_remaining",
                "avg_cost",
                "weighted_avg_cost",
                "units_sold",
                "inventory_value_remaining",
                "stock_status"
            ]
        )
    else:
        stock_summary = (
            received_receipts.groupby(["sku", "description"], dropna=False)
            .agg(
                total_received=("quantity", "sum"),
                total_remaining=("remaining_quantity", "sum"),
                avg_cost=("cost_per_unit", "mean")
            )
            .reset_index()
        )

        weighted_cost_df = (
            received_receipts.groupby(["sku", "description"], dropna=False)
            .apply(
                lambda g: (
                    (g["quantity"] * g["cost_per_unit"]).sum() / g["quantity"].sum()
                    if g["quantity"].sum() > 0 else 0
                ),
                include_groups=False
            )
            .reset_index(name="weighted_avg_cost")
        )

        stock_summary = stock_summary.merge(
            weighted_cost_df,
            on=["sku", "description"],
            how="left"
        )

        if not filtered_sales.empty:
            sold_summary = (
                filtered_sales.groupby("sku", dropna=False)
                .agg(units_sold=("units", "sum"))
                .reset_index()
            )
        else:
            sold_summary = pd.DataFrame(columns=["sku", "units_sold"])

        stock_summary = stock_summary.merge(sold_summary, on="sku", how="left")
        stock_summary["units_sold"] = stock_summary["units_sold"].fillna(0)

        stock_summary["inventory_value_remaining"] = (
            stock_summary["total_remaining"] * stock_summary["weighted_avg_cost"]
        )

        def stock_status(qty):
            if qty <= 0:
                return "Out of Stock"
            elif qty <= 5:
                return "Low Stock"
            else:
                return "In Stock"

        stock_summary["stock_status"] = stock_summary["total_remaining"].apply(stock_status)

        stock_summary = stock_summary.sort_values(
            ["total_remaining", "sku"],
            ascending=[True, True]
        ).reset_index(drop=True)

    # -------------------------
    # TRANSIT / NOT RECEIVED SUMMARY
    # -------------------------
    if transit_receipts.empty:
        transit_summary = pd.DataFrame(
            columns=[
                "invoice_number",
                "sent_date",
                "sku",
                "description",
                "receipt_status",
                "not_received_reason",
                "quantity",
                "cost_per_unit",
                "transit_value"
            ]
        )
    else:
        transit_summary = transit_receipts.copy()
        transit_summary["transit_value"] = transit_summary["quantity"] * transit_summary["cost_per_unit"]

        transit_summary = transit_summary[
            [
                "invoice_number",
                "sent_date",
                "sku",
                "description",
                "receipt_status",
                "not_received_reason",
                "quantity",
                "cost_per_unit",
                "transit_value"
            ]
        ].sort_values(["sent_date", "invoice_number", "sku"], ascending=[False, True, True])

    # -------------------------
    # KPIs
    # -------------------------
    available_skus = int(stock_summary["sku"].nunique()) if not stock_summary.empty else 0
    total_received_units = stock_summary["total_received"].sum() if not stock_summary.empty else 0
    sold_units = stock_summary["units_sold"].sum() if not stock_summary.empty else 0

    # IMPORTANTE:
    # Remaining units debe salir del remaining_quantity real,
    # no de total_received - sold_units
    remaining_units = stock_summary["total_remaining"].sum() if not stock_summary.empty else 0

    remaining_value = stock_summary["inventory_value_remaining"].sum() if not stock_summary.empty else 0
    transit_units = transit_summary["quantity"].sum() if not transit_summary.empty else 0
    transit_value = transit_summary["transit_value"].sum() if not transit_summary.empty else 0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Sold Units", int(round(sold_units)))
    k2.metric("Remaining Units", int(round(remaining_units)))
    k3.metric("Remaining Value", f"${remaining_value:,.2f}")
    k4.metric("Available SKUs", available_skus)

    k5, k6, k7 = st.columns(3)
    k5.metric("Total Received Units", int(round(total_received_units)))
    k6.metric("Transit / Not Received Units", int(round(transit_units)))
    k7.metric("Transit / Not Received Value", f"${transit_value:,.2f}")

    st.divider()

    # -------------------------
    # AVAILABLE INVENTORY TABLE
    # -------------------------
    st.markdown("### Available Inventory")

    if stock_summary.empty:
        st.info("No received inventory available for selected filters.")
    else:
        display_df = stock_summary.copy()

        numeric_cols = [
            "total_received",
            "total_remaining",
            "units_sold",
            "avg_cost",
            "weighted_avg_cost",
            "inventory_value_remaining"
        ]

        for col in numeric_cols:
            display_df[col] = pd.to_numeric(display_df[col], errors="coerce").fillna(0).round(2)

        st.dataframe(
            display_df[
                [
                    "sku",
                    "description",
                    "total_received",
                    "units_sold",
                    "total_remaining",
                    "avg_cost",
                    "weighted_avg_cost",
                    "inventory_value_remaining",
                    "stock_status"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # -------------------------
    # TRANSIT / NOT RECEIVED TABLE
    # -------------------------
    st.markdown("### Inventory In Transit / Not Received")

    if transit_summary.empty:
        st.info("No inventory in transit or pending for selected filters.")
    else:
        display_transit = transit_summary.copy()
        display_transit["sent_date"] = pd.to_datetime(
            display_transit["sent_date"], errors="coerce"
        ).dt.strftime("%Y-%m-%d")

        for col in ["quantity", "cost_per_unit", "transit_value"]:
            display_transit[col] = pd.to_numeric(display_transit[col], errors="coerce").fillna(0).round(2)

        st.dataframe(
            display_transit,
            use_container_width=True,
            hide_index=True
        )