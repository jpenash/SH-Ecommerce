import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_mercadolibre_pending_analysis():
    st.subheader("Mercado Libre Pending Payments Analysis")

    orders_query = text("""
        SELECT
            date,
            order_id,
            pack_id,
            sku,
            units,
            revenue,
            net_amount,
            country,
            status,
            billing_month
        FROM orders
        WHERE marketplace = 'Mercado Libre'
    """)

    financial_query = text("""
        SELECT
            order_id,
            pack_id,
            transaction_type,
            amount
        FROM mercadolibre_financial_transactions
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)
        financial_df = pd.read_sql(financial_query, conn)

    if orders_df.empty:
        st.warning("No Mercado Libre orders found.")
        return

    orders_df["date"] = pd.to_datetime(orders_df["date"], errors="coerce")
    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)

    if financial_df.empty:
        financial_df = pd.DataFrame(columns=["order_id", "pack_id", "transaction_type", "amount"])
    else:
        financial_df["amount"] = pd.to_numeric(financial_df["amount"], errors="coerce").fillna(0)
        financial_df["transaction_type"] = financial_df["transaction_type"].astype(str)

    # Consideramos pagada una orden si existe alguna transacción financiera con ese order_id
    # Ajustamos esto luego si quieres una lógica más fina por transaction_type
    paid_by_order = (
        financial_df.dropna(subset=["order_id"])
        .groupby("order_id", dropna=False)
        .agg(
            paid_amount=("amount", "sum"),
            financial_rows=("order_id", "size")
        )
        .reset_index()
    )

    df = orders_df.merge(paid_by_order, on="order_id", how="left")
    df["paid_amount"] = df["paid_amount"].fillna(0)
    df["financial_rows"] = df["financial_rows"].fillna(0)
    df["is_paid"] = df["financial_rows"] > 0

    # Filtros
    st.markdown("### Filters")
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        sku_filter = st.text_input("SKU")

    with col2:
        order_filter = st.text_input("Order ID")

    with col3:
        country_options = ["All"] + sorted(
            [x for x in df["country"].dropna().astype(str).unique().tolist() if x.strip()]
        )
        country_filter = st.selectbox("Country", country_options)

    with col4:
        status_options = ["All"] + sorted(
            [x for x in df["status"].dropna().astype(str).unique().tolist() if x.strip()]
        )
        status_filter = st.selectbox("Status", status_options)

    col5, col6 = st.columns(2)

    with col5:
        billing_options = ["All"] + sorted(
            [x for x in df["billing_month"].dropna().astype(str).unique().tolist() if x.strip()]
        )
        billing_filter = st.selectbox("Billing Month", billing_options)

    with col6:
        payment_filter = st.selectbox(
            "Payment Condition",
            ["All", "Paid", "Pending"]
        )

    filtered = df.copy()

    if sku_filter:
        filtered = filtered[filtered["sku"].astype(str).str.contains(sku_filter, case=False, na=False)]

    if order_filter:
        filtered = filtered[filtered["order_id"].astype(str).str.contains(order_filter, case=False, na=False)]

    if country_filter != "All":
        filtered = filtered[filtered["country"] == country_filter]

    if status_filter != "All":
        filtered = filtered[filtered["status"] == status_filter]

    if billing_filter != "All":
        filtered = filtered[filtered["billing_month"] == billing_filter]

    if payment_filter == "Paid":
        filtered = filtered[filtered["is_paid"]]
    elif payment_filter == "Pending":
        filtered = filtered[~filtered["is_paid"]]

    if filtered.empty:
        st.warning("No data found for selected filters.")
        return

    paid_df = filtered[filtered["is_paid"]]
    pending_df = filtered[~filtered["is_paid"]]

    cancelled_df = filtered[
        filtered["status"].astype(str).str.contains("cancel", case=False, na=False)
    ]

    returned_df = filtered[
        filtered["status"].astype(str).str.contains("return|refund|devol", case=False, na=False)
    ]

    # KPIs
    colA, colB, colC, colD = st.columns(4)
    colA.metric("Paid Orders", int(paid_df["order_id"].nunique()))
    colB.metric("Pending Orders", int(pending_df["order_id"].nunique()))
    colC.metric("Cancelled Orders", int(cancelled_df["order_id"].nunique()))
    colD.metric("Returned Orders", int(returned_df["order_id"].nunique()))

    colE, colF, colG = st.columns(3)
    colE.metric("Paid Net", f"${paid_df['net_amount'].sum():,.2f}")
    colF.metric("Pending Net", f"${pending_df['net_amount'].sum():,.2f}")
    colG.metric("Pending Units", int(pending_df["units"].sum()))

    st.divider()

    st.subheader("Orders Pending Payment")
    pending_display = pending_df.copy()
    pending_display["date"] = pending_display["date"].dt.strftime("%Y-%m-%d")
    pending_display["revenue"] = pending_display["revenue"].round(2)
    pending_display["net_amount"] = pending_display["net_amount"].round(2)
    pending_display["paid_amount"] = pending_display["paid_amount"].round(2)

    st.dataframe(
        pending_display[
            [
                "date",
                "order_id",
                "pack_id",
                "sku",
                "units",
                "revenue",
                "net_amount",
                "paid_amount",
                "country",
                "status",
                "billing_month"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    st.subheader("Orders Paid")
    paid_display = paid_df.copy()
    paid_display["date"] = paid_display["date"].dt.strftime("%Y-%m-%d")
    paid_display["revenue"] = paid_display["revenue"].round(2)
    paid_display["net_amount"] = paid_display["net_amount"].round(2)
    paid_display["paid_amount"] = paid_display["paid_amount"].round(2)

    st.dataframe(
        paid_display[
            [
                "date",
                "order_id",
                "pack_id",
                "sku",
                "units",
                "revenue",
                "net_amount",
                "paid_amount",
                "country",
                "status",
                "billing_month"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )