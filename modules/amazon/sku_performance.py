import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_amazon_sku_performance():
    st.subheader("Amazon SKU Performance")

    # -------------------------
    # LOAD AMAZON ADJUSTED SALES
    # -------------------------
    sales_query = """
        SELECT
            matched_sku AS sku,
            raw_sku,
            adjusted_units AS units,
            adjusted_revenue AS revenue
        FROM amazon_sales_adjusted
        WHERE COALESCE(matched_sku, '') <> ''
    """

    # -------------------------
    # LOAD AMAZON COGS FROM FIFO
    # -------------------------
    cogs_query = """
        SELECT
            sku,
            SUM(quantity_allocated) AS allocated_units,
            SUM(quantity_allocated * cost_per_unit) AS cogs
        FROM inventory_allocations
        WHERE marketplace = 'Amazon'
        GROUP BY sku
    """

    sales_df = pd.read_sql(text(sales_query), engine)
    cogs_df = pd.read_sql(text(cogs_query), engine)

    if sales_df.empty:
        st.warning("No Amazon adjusted sales data found.")
        return

    # -------------------------
    # CLEAN SALES
    # -------------------------
    sales_df["sku"] = sales_df["sku"].astype(str).str.strip()
    sales_df["raw_sku"] = sales_df["raw_sku"].astype(str).str.strip()
    sales_df["units"] = pd.to_numeric(sales_df["units"], errors="coerce").fillna(0)
    sales_df["revenue"] = pd.to_numeric(sales_df["revenue"], errors="coerce").fillna(0)

    # -------------------------
    # CLEAN COGS
    # -------------------------
    if not cogs_df.empty:
        cogs_df["sku"] = cogs_df["sku"].astype(str).str.strip()
        cogs_df["allocated_units"] = pd.to_numeric(cogs_df["allocated_units"], errors="coerce").fillna(0)
        cogs_df["cogs"] = pd.to_numeric(cogs_df["cogs"], errors="coerce").fillna(0)
    else:
        cogs_df = pd.DataFrame(columns=["sku", "allocated_units", "cogs"])

    # -------------------------
    # SALES SUMMARY BY SKU
    # -------------------------
    sku_sales = (
        sales_df.groupby("sku", dropna=False)
        .agg(
            raw_sku_example=("raw_sku", "first"),
            units_sold=("units", "sum"),
            revenue=("revenue", "sum")
        )
        .reset_index()
    )

    # -------------------------
    # MERGE WITH COGS
    # -------------------------
    sku_table = sku_sales.merge(cogs_df, on="sku", how="left")
    sku_table["allocated_units"] = sku_table["allocated_units"].fillna(0)
    sku_table["cogs"] = sku_table["cogs"].fillna(0)

    # -------------------------
    # CALCULATED METRICS
    # -------------------------
    sku_table["gross_profit"] = sku_table["revenue"] - sku_table["cogs"]

    sku_table["avg_sell_price"] = sku_table.apply(
        lambda row: (row["revenue"] / row["units_sold"]) if row["units_sold"] > 0 else 0,
        axis=1
    )

    sku_table["avg_cost"] = sku_table.apply(
        lambda row: (row["cogs"] / row["allocated_units"]) if row["allocated_units"] > 0 else 0,
        axis=1
    )

    sku_table["profit_per_unit"] = sku_table.apply(
        lambda row: (row["gross_profit"] / row["allocated_units"]) if row["allocated_units"] > 0 else 0,
        axis=1
    )

    sku_table["margin_pct"] = sku_table.apply(
        lambda row: (row["gross_profit"] / row["revenue"] * 100) if row["revenue"] > 0 else 0,
        axis=1
    )

    sku_table["units_not_allocated"] = sku_table["units_sold"] - sku_table["allocated_units"]

    # -------------------------
    # SORTED TABLES
    # -------------------------
    top_units_table = sku_table.sort_values(
        ["units_sold", "revenue"],
        ascending=[False, False]
    ).reset_index(drop=True)

    top_profit_table = sku_table.sort_values(
        ["gross_profit", "revenue"],
        ascending=[False, False]
    ).reset_index(drop=True)

    # -------------------------
    # KPIs
    # -------------------------
    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total SKUs", int(sku_table["sku"].nunique()))
    col2.metric("Total Units Sold", f"{sku_table['units_sold'].sum():,.2f}")
    col3.metric("Total Revenue", f"${sku_table['revenue'].sum():,.2f}")
    col4.metric("Total Gross Profit", f"${sku_table['gross_profit'].sum():,.2f}")

    col5, col6, col7 = st.columns(3)
    col5.metric("Total COGS", f"${sku_table['cogs'].sum():,.2f}")
    col6.metric("Allocated Units", f"{sku_table['allocated_units'].sum():,.2f}")
    col7.metric("Units Not Allocated", f"{sku_table['units_not_allocated'].sum():,.2f}")

    st.divider()

    # -------------------------
    # TOP BY UNITS
    # -------------------------
    st.subheader("Top 20 SKUs by Units Sold")

    display_units = top_units_table.copy()
    numeric_cols = [
        "units_sold",
        "allocated_units",
        "units_not_allocated",
        "revenue",
        "cogs",
        "gross_profit",
        "avg_sell_price",
        "avg_cost",
        "profit_per_unit",
        "margin_pct"
    ]

    for col in numeric_cols:
        display_units[col] = pd.to_numeric(display_units[col], errors="coerce").fillna(0).round(2)

    st.dataframe(
        display_units[
            [
                "sku",
                "raw_sku_example",
                "units_sold",
                "allocated_units",
                "units_not_allocated",
                "revenue",
                "cogs",
                "gross_profit",
                "margin_pct"
            ]
        ].head(20),
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    # -------------------------
    # TOP BY GROSS PROFIT
    # -------------------------
    st.subheader("Top 20 SKUs by Gross Profit")

    display_profit = top_profit_table.copy()
    for col in numeric_cols:
        display_profit[col] = pd.to_numeric(display_profit[col], errors="coerce").fillna(0).round(2)

    st.dataframe(
        display_profit[
            [
                "sku",
                "raw_sku_example",
                "units_sold",
                "allocated_units",
                "revenue",
                "cogs",
                "gross_profit",
                "avg_sell_price",
                "avg_cost",
                "profit_per_unit",
                "margin_pct"
            ]
        ].head(20),
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    # -------------------------
    # FULL TABLE
    # -------------------------
    st.subheader("Full SKU Performance Table")

    display_full = sku_table.copy()
    for col in numeric_cols:
        display_full[col] = pd.to_numeric(display_full[col], errors="coerce").fillna(0).round(2)

    display_full = display_full.sort_values(
        ["gross_profit", "units_sold"],
        ascending=[False, False]
    ).reset_index(drop=True)

    st.dataframe(
        display_full[
            [
                "sku",
                "raw_sku_example",
                "units_sold",
                "allocated_units",
                "units_not_allocated",
                "revenue",
                "cogs",
                "gross_profit",
                "avg_sell_price",
                "avg_cost",
                "profit_per_unit",
                "margin_pct"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )