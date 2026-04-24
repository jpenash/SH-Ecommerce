import streamlit as st
import pandas as pd
from sqlalchemy import text
from db import engine


def show_mercadolibre_profit_dashboard():
    st.subheader("Mercado Libre Profit Dashboard")

    # -------------------------------------------------
    # CONFIGURACIÓN DE STATUS
    # -------------------------------------------------
    # 1) CANCELADOS -> NO cuentan
    EXCLUDED_STATUSES = {
        "cancelled",
        "canceled",
        "package canceled by mercado libre",
        "package cancelled by mercado libre",
    }

    # 2) RETORNOS / REFUNDS -> SÍ cuentan, porque hubo salida real
    #    Se mantiene el COGS para reflejar la pérdida/impacto real.
    RETURN_REFUND_STATUSES = {
        "return",
        "returned",
        "refund",
        "refunded",
        "mediation refund to the buyer",
    }

    # -------------------------------------------------
    # QUERIES
    # -------------------------------------------------
    orders_query = text("""
        SELECT
            order_id,
            sku,
            units,
            revenue,
            net_amount,
            status,
            country,
            billing_month
        FROM orders
        WHERE marketplace = 'Mercado Libre'
    """)

    fifo_cogs_query = text("""
        SELECT
            order_id,
            sku,
            SUM(quantity_allocated * cost_per_unit) AS fifo_cogs
        FROM inventory_allocations
        WHERE marketplace = 'Mercado Libre'
        GROUP BY order_id, sku
    """)

    manual_adjustments_query = text("""
        SELECT
            order_id,
            sku,
            corrected_total_cogs
        FROM order_cost_adjustments
        WHERE marketplace = 'Mercado Libre'
    """)

    with engine.connect() as conn:
        orders_df = pd.read_sql(orders_query, conn)
        fifo_cogs_df = pd.read_sql(fifo_cogs_query, conn)
        manual_adj_df = pd.read_sql(manual_adjustments_query, conn)

    if orders_df.empty:
        st.warning("No Mercado Libre order data found.")
        return

    # -------------------------------------------------
    # LIMPIEZA
    # -------------------------------------------------
    text_cols = ["order_id", "sku", "status", "country", "billing_month"]
    for col in text_cols:
        if col in orders_df.columns:
            orders_df[col] = (
                orders_df[col]
                .astype(str)
                .fillna("")
                .str.strip()
            )

    orders_df["status_normalized"] = (
        orders_df["status"]
        .astype(str)
        .str.strip()
        .str.lower()
    )

    orders_df["units"] = pd.to_numeric(orders_df["units"], errors="coerce").fillna(0)
    orders_df["revenue"] = pd.to_numeric(orders_df["revenue"], errors="coerce").fillna(0)
    orders_df["net_amount"] = pd.to_numeric(orders_df["net_amount"], errors="coerce").fillna(0)

    if not fifo_cogs_df.empty:
        fifo_cogs_df["order_id"] = fifo_cogs_df["order_id"].astype(str).str.strip()
        fifo_cogs_df["sku"] = fifo_cogs_df["sku"].astype(str).str.strip()
        fifo_cogs_df["fifo_cogs"] = pd.to_numeric(
            fifo_cogs_df["fifo_cogs"], errors="coerce"
        ).fillna(0)
    else:
        fifo_cogs_df = pd.DataFrame(columns=["order_id", "sku", "fifo_cogs"])

    if not manual_adj_df.empty:
        manual_adj_df["order_id"] = manual_adj_df["order_id"].astype(str).str.strip()
        manual_adj_df["sku"] = manual_adj_df["sku"].astype(str).str.strip()
        manual_adj_df["corrected_total_cogs"] = pd.to_numeric(
            manual_adj_df["corrected_total_cogs"], errors="coerce"
        ).fillna(0)
    else:
        manual_adj_df = pd.DataFrame(columns=["order_id", "sku", "corrected_total_cogs"])

    # -------------------------------------------------
    # CLASIFICACIÓN DE ÓRDENES SEGÚN STATUS
    # -------------------------------------------------
    def classify_status(status_normalized: str) -> str:
        if status_normalized in EXCLUDED_STATUSES:
            return "excluded_cancelled"
        elif status_normalized in RETURN_REFUND_STATUSES:
            return "return_refund"
        else:
            return "sale"

    orders_df["order_type"] = orders_df["status_normalized"].apply(classify_status)

    # -------------------------------------------------
    # EXCLUIR CANCELADOS DEL DASHBOARD
    # -------------------------------------------------
    # Cancelados / package canceled NO se toman en cuenta.
    orders_df = orders_df[orders_df["order_type"] != "excluded_cancelled"].copy()

    if orders_df.empty:
        st.warning("All Mercado Libre orders were excluded by status rules.")
        return

    # -------------------------------------------------
    # FILTROS
    # -------------------------------------------------
    st.markdown("### Filters")
    col1, col2, col3 = st.columns(3)

    with col1:
        country_options = ["All"] + sorted(
            [x for x in orders_df["country"].dropna().astype(str).unique().tolist() if x.strip() and x != "nan"]
        )
        country_filter = st.selectbox("Country", country_options)

    with col2:
        status_options = ["All"] + sorted(
            [x for x in orders_df["status"].dropna().astype(str).unique().tolist() if x.strip() and x != "nan"]
        )
        status_filter = st.selectbox("Status", status_options)

    with col3:
        billing_options = ["All"] + sorted(
            [x for x in orders_df["billing_month"].dropna().astype(str).unique().tolist() if x.strip() and x != "nan"]
        )
        billing_filter = st.selectbox("Billing Month", billing_options)

    filtered_orders = orders_df.copy()

    if country_filter != "All":
        filtered_orders = filtered_orders[filtered_orders["country"] == country_filter]

    if status_filter != "All":
        filtered_orders = filtered_orders[filtered_orders["status"] == status_filter]

    if billing_filter != "All":
        filtered_orders = filtered_orders[filtered_orders["billing_month"] == billing_filter]

    if filtered_orders.empty:
        st.warning("No data found for selected filters.")
        return

    # -------------------------------------------------
    # UNIR COGS FIFO Y AJUSTES MANUALES
    # -------------------------------------------------
    order_profit_df = filtered_orders.merge(
        fifo_cogs_df,
        on=["order_id", "sku"],
        how="left"
    )

    order_profit_df = order_profit_df.merge(
        manual_adj_df,
        on=["order_id", "sku"],
        how="left"
    )

    order_profit_df["fifo_cogs"] = pd.to_numeric(
        order_profit_df["fifo_cogs"], errors="coerce"
    ).fillna(0)

    order_profit_df["corrected_total_cogs"] = pd.to_numeric(
        order_profit_df["corrected_total_cogs"], errors="coerce"
    )

    # Si hay ajuste manual, usarlo. Si no, usar FIFO.
    order_profit_df["final_cogs"] = order_profit_df["corrected_total_cogs"].fillna(
        order_profit_df["fifo_cogs"]
    )

    # -------------------------------------------------
    # LÓGICA ECONÓMICA CORREGIDA
    # -------------------------------------------------
    # SALE:
    #   revenue/net_amount/cogs normales
    #
    # RETURN_REFUND:
    #   se mantiene el COGS para reflejar que sí hubo salida / costo real,
    #   y se deja net_amount como venga de la orden para que refleje la pérdida real.
    #
    # EXCLUDED_CANCELLED:
    #   ya fueron removidas arriba.

    order_profit_df["effective_revenue"] = order_profit_df["revenue"]
    order_profit_df["effective_net_amount"] = order_profit_df["net_amount"]
    order_profit_df["effective_cogs"] = order_profit_df["final_cogs"]

    # Profit por orden
    order_profit_df["gross_profit"] = (
        order_profit_df["effective_revenue"] - order_profit_df["effective_cogs"]
    )

    order_profit_df["net_profit_before_extra_fees"] = (
        order_profit_df["effective_net_amount"] - order_profit_df["effective_cogs"]
    )

    # Márgenes
    order_profit_df["gross_margin_pct"] = order_profit_df.apply(
        lambda row: (
            row["gross_profit"] / row["effective_revenue"] * 100
            if row["effective_revenue"] > 0 else 0
        ),
        axis=1
    )

    order_profit_df["net_margin_pct"] = order_profit_df.apply(
        lambda row: (
            row["net_profit_before_extra_fees"] / row["effective_net_amount"] * 100
            if row["effective_net_amount"] > 0 else 0
        ),
        axis=1
    )

    # -------------------------------------------------
    # RESUMEN POR TIPO DE ORDEN
    # -------------------------------------------------
    st.markdown("### Order Type Summary")

    order_type_summary = (
        order_profit_df.groupby("order_type", dropna=False)
        .agg(
            orders=("order_id", "nunique"),
            rows=("order_id", "count"),
            units=("units", "sum"),
            revenue=("effective_revenue", "sum"),
            net_amount=("effective_net_amount", "sum"),
            cogs=("effective_cogs", "sum"),
            net_profit=("net_profit_before_extra_fees", "sum"),
        )
        .reset_index()
    )

    for col in ["units", "revenue", "net_amount", "cogs", "net_profit"]:
        order_type_summary[col] = pd.to_numeric(
            order_type_summary[col], errors="coerce"
        ).fillna(0).round(2)

    st.dataframe(order_type_summary, use_container_width=True, hide_index=True)

    # -------------------------------------------------
    # AGRUPAR POR SKU PARA EL DASHBOARD
    # -------------------------------------------------
    profit_df = (
        order_profit_df.groupby("sku", dropna=False)
        .agg(
            units_sold=("units", "sum"),
            revenue=("effective_revenue", "sum"),
            net_amount=("effective_net_amount", "sum"),
            cogs=("effective_cogs", "sum"),
            gross_profit=("gross_profit", "sum"),
            net_profit_before_extra_fees=("net_profit_before_extra_fees", "sum"),
        )
        .reset_index()
    )

    profit_df["gross_margin_pct"] = profit_df.apply(
        lambda row: (
            row["gross_profit"] / row["revenue"] * 100
            if row["revenue"] > 0 else 0
        ),
        axis=1
    )

    profit_df["net_margin_pct"] = profit_df.apply(
        lambda row: (
            row["net_profit_before_extra_fees"] / row["net_amount"] * 100
            if row["net_amount"] > 0 else 0
        ),
        axis=1
    )

    profit_df = profit_df.sort_values(
        "net_profit_before_extra_fees", ascending=False
    ).reset_index(drop=True)

    # -------------------------------------------------
    # KPIs
    # -------------------------------------------------
    colA, colB, colC, colD, colE = st.columns(5)
    colA.metric("Units Sold", int(profit_df["units_sold"].sum()))
    colB.metric("Revenue", f"${profit_df['revenue'].sum():,.2f}")
    colC.metric("Net Amount", f"${profit_df['net_amount'].sum():,.2f}")
    colD.metric("COGS", f"${profit_df['cogs'].sum():,.2f}")
    colE.metric("Net Profit", f"${profit_df['net_profit_before_extra_fees'].sum():,.2f}")

    st.divider()

    # -------------------------------------------------
    # PROFIT BY SKU
    # -------------------------------------------------
    st.subheader("Profit by SKU")

    display_df = profit_df.copy()
    numeric_cols = [
        "revenue",
        "net_amount",
        "cogs",
        "gross_profit",
        "net_profit_before_extra_fees",
        "gross_margin_pct",
        "net_margin_pct",
    ]

    for col in numeric_cols:
        display_df[col] = pd.to_numeric(display_df[col], errors="coerce").fillna(0).round(2)

    st.dataframe(
        display_df[
            [
                "sku",
                "units_sold",
                "revenue",
                "net_amount",
                "cogs",
                "gross_profit",
                "net_profit_before_extra_fees",
                "gross_margin_pct",
                "net_margin_pct",
            ]
        ],
        use_container_width=True,
        hide_index=True
    )

    # -------------------------------------------------
    # DETALLE DE ÓRDENES DE RETORNO / REFUND
    # -------------------------------------------------
    return_refund_df = order_profit_df[
        order_profit_df["order_type"] == "return_refund"
    ].copy()

    if not return_refund_df.empty:
        st.divider()
        st.subheader("Return / Refund / Mediation Refund Orders")

        return_refund_display = return_refund_df[
            [
                "order_id",
                "sku",
                "status",
                "units",
                "effective_revenue",
                "effective_net_amount",
                "fifo_cogs",
                "corrected_total_cogs",
                "effective_cogs",
                "net_profit_before_extra_fees",
            ]
        ].copy()

        return_refund_display = return_refund_display.rename(
            columns={
                "effective_revenue": "revenue",
                "effective_net_amount": "net_amount",
                "effective_cogs": "cogs",
            }
        )

        for col in [
            "revenue",
            "net_amount",
            "fifo_cogs",
            "corrected_total_cogs",
            "cogs",
            "net_profit_before_extra_fees",
        ]:
            return_refund_display[col] = pd.to_numeric(
                return_refund_display[col], errors="coerce"
            ).fillna(0).round(2)

        st.dataframe(
            return_refund_display.sort_values("net_profit_before_extra_fees", ascending=True),
            use_container_width=True,
            hide_index=True
        )

    # -------------------------------------------------
    # DETALLE OPCIONAL DE ÓRDENES AJUSTADAS MANUALMENTE
    # -------------------------------------------------
    adjusted_orders_df = order_profit_df[
        order_profit_df["corrected_total_cogs"].notna()
    ].copy()

    if not adjusted_orders_df.empty:
        st.divider()
        st.subheader("Orders With Manual Cost Adjustments")

        adjusted_orders_df = adjusted_orders_df[
            [
                "order_id",
                "sku",
                "status",
                "order_type",
                "units",
                "effective_revenue",
                "effective_net_amount",
                "fifo_cogs",
                "corrected_total_cogs",
                "effective_cogs",
                "net_profit_before_extra_fees",
            ]
        ].copy()

        adjusted_orders_df = adjusted_orders_df.rename(
            columns={
                "effective_revenue": "revenue",
                "effective_net_amount": "net_amount",
                "effective_cogs": "cogs",
            }
        )

        for col in [
            "revenue",
            "net_amount",
            "fifo_cogs",
            "corrected_total_cogs",
            "cogs",
            "net_profit_before_extra_fees",
        ]:
            adjusted_orders_df[col] = pd.to_numeric(
                adjusted_orders_df[col], errors="coerce"
            ).fillna(0).round(2)

        st.dataframe(
            adjusted_orders_df.sort_values("net_profit_before_extra_fees", ascending=True),
            use_container_width=True,
            hide_index=True
        )