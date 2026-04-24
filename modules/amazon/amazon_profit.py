import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_amazon_profit():
    st.subheader("Amazon Profit Dashboard")

    orders_query = text("""
        SELECT
            sku,
            units,
            revenue
        FROM orders
        WHERE marketplace = 'Amazon'
    """)

    cogs_query = text("""
        SELECT
            sku,
            SUM(quantity_allocated * cost_per_unit) AS cogs
        FROM inventory_allocations
        WHERE marketplace = 'Amazon'
        GROUP BY sku
    """)

    financial_query = text("""
        SELECT
            sku,
            transaction_type,
            total_amount
        FROM amazon_financial_transactions
        WHERE sku IS NOT NULL
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)
        cogs_df = pd.read_sql(cogs_query, conn)
        financial_df = pd.read_sql(financial_query, conn)

    if orders_df.empty:
        st.warning("No Amazon order data found.")
        return

    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)

    if cogs_df.empty:
        cogs_df = pd.DataFrame(columns=["sku", "cogs"])
    else:
        cogs_df["cogs"] = pd.to_numeric(cogs_df["cogs"], errors="coerce").fillna(0)

    if financial_df.empty:
        financial_df = pd.DataFrame(columns=["sku", "transaction_type", "total_amount"])
    else:
        financial_df["total_amount"] = pd.to_numeric(financial_df["total_amount"], errors="coerce").fillna(0)

    st.markdown("### Filters")
    col1, col2 = st.columns(2)

    with col1:
        sku_filter = st.text_input("SKU")

    with col2:
        include_all_financial = st.checkbox(
            "Include all financial rows",
            value=False,
            help="Unchecked = only Order Payment rows for net received. Checked = includes refunds, reimbursements, service fees, and other transaction types."
        )

    filtered_orders = orders_df.copy()
    filtered_cogs = cogs_df.copy()
    filtered_financial = financial_df.copy()

    if sku_filter:
        filtered_orders = filtered_orders[
            filtered_orders["sku"].astype(str).str.contains(sku_filter, case=False, na=False)
        ]
        filtered_cogs = filtered_cogs[
            filtered_cogs["sku"].astype(str).str.contains(sku_filter, case=False, na=False)
        ]
        filtered_financial = filtered_financial[
            filtered_financial["sku"].astype(str).str.contains(sku_filter, case=False, na=False)
        ]

    if filtered_orders.empty:
        st.warning("No Amazon data found for selected filters.")
        return

    # Revenue summary
    revenue_summary = (
        filtered_orders.groupby("sku", dropna=False)
        .agg(
            units_sold=("units", "sum"),
            gross_revenue=("revenue", "sum")
        )
        .reset_index()
    )

    # Financial summary
    if not include_all_financial:
        filtered_financial = filtered_financial[
            filtered_financial["transaction_type"].astype(str).str.lower() == "order payment"
        ]

    if filtered_financial.empty:
        financial_summary = pd.DataFrame(columns=["sku", "net_received"])
    else:
        financial_summary = (
            filtered_financial.groupby("sku", dropna=False)
            .agg(
                net_received=("total_amount", "sum")
            )
            .reset_index()
        )

    # Merge
    profit_df = revenue_summary.merge(filtered_cogs, on="sku", how="left")
    profit_df = profit_df.merge(financial_summary, on="sku", how="left")

    profit_df["cogs"] = profit_df["cogs"].fillna(0)
    profit_df["net_received"] = profit_df["net_received"].fillna(0)

    profit_df["gross_profit"] = profit_df["gross_revenue"] - profit_df["cogs"]
    profit_df["net_profit"] = profit_df["net_received"] - profit_df["cogs"]

    profit_df["gross_margin_pct"] = profit_df.apply(
        lambda row: (row["gross_profit"] / row["gross_revenue"] * 100) if row["gross_revenue"] > 0 else 0,
        axis=1
    )

    profit_df["net_margin_pct"] = profit_df.apply(
        lambda row: (row["net_profit"] / row["net_received"] * 100) if row["net_received"] > 0 else 0,
        axis=1
    )

    profit_df = profit_df.sort_values("net_profit", ascending=False).reset_index(drop=True)

    # KPIs
    colA, colB, colC, colD, colE = st.columns(5)
    colA.metric("Units Sold", int(profit_df["units_sold"].sum()))
    colB.metric("Gross Revenue", f"${profit_df['gross_revenue'].sum():,.2f}")
    colC.metric("Net Received", f"${profit_df['net_received'].sum():,.2f}")
    colD.metric("COGS", f"${profit_df['cogs'].sum():,.2f}")
    colE.metric("Net Profit", f"${profit_df['net_profit'].sum():,.2f}")

    st.divider()

    st.subheader("Profit by SKU")

    display_df = profit_df.copy()
    for col in [
        "gross_revenue",
        "net_received",
        "cogs",
        "gross_profit",
        "net_profit",
        "gross_margin_pct",
        "net_margin_pct"
    ]:
        display_df[col] = display_df[col].round(2)

    st.dataframe(
        display_df[
            [
                "sku",
                "units_sold",
                "gross_revenue",
                "net_received",
                "cogs",
                "gross_profit",
                "net_profit",
                "gross_margin_pct",
                "net_margin_pct"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )