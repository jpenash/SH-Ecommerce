import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_amazon_order_level_profit():
    st.subheader("Amazon Order-Level Profit")

    orders_query = text("""
        SELECT
            order_id,
            sku,
            units,
            revenue,
            date
        FROM orders
        WHERE marketplace = 'Amazon'
    """)

    cogs_query = text("""
        SELECT
            order_id,
            sku,
            SUM(quantity_allocated * cost_per_unit) AS cogs
        FROM inventory_allocations
        WHERE marketplace = 'Amazon'
        GROUP BY order_id, sku
    """)

    financial_query = text("""
        SELECT
            order_id,
            sku,
            transaction_type,
            total_amount
        FROM amazon_financial_transactions
        WHERE order_id IS NOT NULL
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
    orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")

    if cogs_df.empty:
        cogs_df = pd.DataFrame(columns=["order_id", "sku", "cogs"])
    else:
        cogs_df["cogs"] = pd.to_numeric(cogs_df["cogs"], errors="coerce").fillna(0)

    if financial_df.empty:
        financial_df = pd.DataFrame(columns=["order_id", "sku", "transaction_type", "total_amount"])
    else:
        financial_df["total_amount"] = pd.to_numeric(financial_df["total_amount"], errors="coerce").fillna(0)

    st.markdown("### Filters")
    col1, col2, col3 = st.columns(3)

    with col1:
        order_filter = st.text_input("Order ID")

    with col2:
        sku_filter = st.text_input("SKU")

    with col3:
        include_all_financial = st.checkbox(
            "Include all financial rows",
            value=False,
            help="Unchecked = only Order Payment rows. Checked = includes refunds, reimbursements, service fees, and other transaction types."
        )

    filtered_orders = orders_df.copy()
    filtered_cogs = cogs_df.copy()
    filtered_financial = financial_df.copy()

    if order_filter:
        filtered_orders = filtered_orders[
            filtered_orders["order_id"].astype(str).str.contains(order_filter, case=False, na=False)
        ]
        filtered_cogs = filtered_cogs[
            filtered_cogs["order_id"].astype(str).str.contains(order_filter, case=False, na=False)
        ]
        filtered_financial = filtered_financial[
            filtered_financial["order_id"].astype(str).str.contains(order_filter, case=False, na=False)
        ]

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

    # Orders summary at order+sku level
    orders_summary = (
        filtered_orders.groupby(["order_id", "sku"], dropna=False)
        .agg(
            date=("date", "max"),
            units_sold=("units", "sum"),
            gross_revenue=("revenue", "sum")
        )
        .reset_index()
    )

    # Financial summary at order+sku level
    if not include_all_financial:
        filtered_financial = filtered_financial[
            filtered_financial["transaction_type"].astype(str).str.lower() == "order payment"
        ]

    # Try order_id + sku first
    fin_with_sku = filtered_financial[
        filtered_financial["sku"].notna() & (filtered_financial["sku"].astype(str).str.strip() != "")
    ]

    financial_summary = (
        fin_with_sku.groupby(["order_id", "sku"], dropna=False)
        .agg(net_received=("total_amount", "sum"))
        .reset_index()
    ) if not fin_with_sku.empty else pd.DataFrame(columns=["order_id", "sku", "net_received"])

    df = orders_summary.merge(financial_summary, on=["order_id", "sku"], how="left")
    df["net_received"] = df["net_received"].fillna(0)

    # Fallback: if some rows still have 0 net_received, try order-level match
    missing_net = df["net_received"] == 0
    if missing_net.any():
        fin_order_only = (
            filtered_financial.groupby("order_id", dropna=False)
            .agg(net_received_order=("total_amount", "sum"))
            .reset_index()
        ) if not filtered_financial.empty else pd.DataFrame(columns=["order_id", "net_received_order"])

        df = df.merge(fin_order_only, on="order_id", how="left")
        df["net_received_order"] = df["net_received_order"].fillna(0)
        df.loc[missing_net, "net_received"] = df.loc[missing_net, "net_received_order"]
        df = df.drop(columns=["net_received_order"])

    # Merge COGS
    df = df.merge(filtered_cogs, on=["order_id", "sku"], how="left")
    df["cogs"] = df["cogs"].fillna(0)

    # Profit
    df["gross_profit"] = df["gross_revenue"] - df["cogs"]
    df["net_profit"] = df["net_received"] - df["cogs"]

    df["gross_margin_pct"] = df.apply(
        lambda row: (row["gross_profit"] / row["gross_revenue"] * 100) if row["gross_revenue"] > 0 else 0,
        axis=1
    )

    df["net_margin_pct"] = df.apply(
        lambda row: (row["net_profit"] / row["net_received"] * 100) if row["net_received"] > 0 else 0,
        axis=1
    )

    df = df.sort_values(["date", "net_profit"], ascending=[False, False]).reset_index(drop=True)

    # KPIs
    colA, colB, colC, colD, colE = st.columns(5)
    colA.metric("Orders", int(df["order_id"].nunique()))
    colB.metric("Units Sold", int(df["units_sold"].sum()))
    colC.metric("Gross Revenue", f"${df['gross_revenue'].sum():,.2f}")
    colD.metric("Net Received", f"${df['net_received'].sum():,.2f}")
    colE.metric("Net Profit", f"${df['net_profit'].sum():,.2f}")

    st.divider()

    display_df = df.copy()
    display_df["date"] = pd.to_datetime(display_df["date"], errors="coerce").dt.strftime("%Y-%m-%d")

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

    st.subheader("Order-Level Profit Detail")
    st.dataframe(
        display_df[
            [
                "date",
                "order_id",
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