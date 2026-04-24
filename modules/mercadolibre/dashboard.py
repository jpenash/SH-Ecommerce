import streamlit as st
import pandas as pd
import plotly.express as px
from db import engine
from datetime import date


def show_mercadolibre_dashboard():
    st.markdown("""
        <style>
        .main-title {
            font-size: 34px;
            font-weight: 700;
            margin-bottom: 5px;
            color: #111827;
        }
        .sub-title {
            font-size: 16px;
            color: #6b7280;
            margin-bottom: 25px;
        }
        .section-title {
            font-size: 20px;
            font-weight: 700;
            margin-top: 10px;
            margin-bottom: 10px;
            color: #111827;
        }
        .kpi-card {
            background: white;
            padding: 20px;
            border-radius: 18px;
            box-shadow: 0 4px 14px rgba(0,0,0,0.06);
            border: 1px solid #f1f5f9;
        }
        .kpi-label {
            font-size: 14px;
            color: #6b7280;
            margin-bottom: 8px;
        }
        .kpi-value {
            font-size: 28px;
            font-weight: 700;
            color: #111827;
        }
        </style>
    """, unsafe_allow_html=True)

    st.markdown('<div class="main-title">Mercado Libre Sales Dashboard</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Daily and historical sales overview for Mercado Libre orders.</div>',
        unsafe_allow_html=True
    )

    query = """
        SELECT
            date,
            marketplace,
            order_id,
            sku,
            units,
            revenue,
            net_amount,
            country,
            status,
            pack_id,
            billing_month
        FROM orders
        WHERE marketplace = 'Mercado Libre'
    """

    df = pd.read_sql(query, engine)

    if df.empty:
        st.warning("No Mercado Libre orders found in database.")
        return

    # -------------------------
    # CLEAN
    # -------------------------
    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)
    df["net_amount"] = pd.to_numeric(df["net_amount"], errors="coerce").fillna(0)
    df["units"] = pd.to_numeric(df["units"], errors="coerce").fillna(0)

    text_cols = ["order_id", "sku", "country", "status", "pack_id", "billing_month"]
    for col in text_cols:
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str).str.strip()

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["order_id"] != ""].copy()
    df["date_only"] = df["date"].dt.date

    # -------------------------
    # HISTORICAL SNAPSHOT
    # -------------------------
    historical_revenue = df["revenue"].sum()
    historical_net = df["net_amount"].sum()
    historical_orders = df["order_id"].nunique()
    historical_units = df["units"].sum()
    historical_aov = historical_revenue / historical_orders if historical_orders > 0 else 0

    st.markdown('<div class="section-title">Historical Snapshot</div>', unsafe_allow_html=True)

    h1, h2, h3, h4, h5 = st.columns(5)

    with h1:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Historical Revenue</div>
                <div class="kpi-value">${historical_revenue:,.2f}</div>
            </div>
        """, unsafe_allow_html=True)

    with h2:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Historical Net</div>
                <div class="kpi-value">${historical_net:,.2f}</div>
            </div>
        """, unsafe_allow_html=True)

    with h3:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Historical Orders</div>
                <div class="kpi-value">{historical_orders:,}</div>
            </div>
        """, unsafe_allow_html=True)

    with h4:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Historical Units</div>
                <div class="kpi-value">{int(historical_units):,}</div>
            </div>
        """, unsafe_allow_html=True)

    with h5:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Historical AOV</div>
                <div class="kpi-value">${historical_aov:,.2f}</div>
            </div>
        """, unsafe_allow_html=True)

    st.markdown("##")

    # -------------------------
    # FILTERS
    # -------------------------
    st.markdown('<div class="section-title">Filters</div>', unsafe_allow_html=True)

    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])

    with f1:
        period = st.selectbox(
            "Select Period",
            ["Today", "Last 7 Days", "This Month", "Last 30 Days", "Historical", "Custom Range"],
            index=3,
            key="ml_dashboard_period"
        )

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

    elif period == "Historical":
        start_date = None
        end_date = None

    elif period == "Custom Range":
        with f2:
            custom_start = st.date_input(
                "Start Date",
                value=date.today().replace(day=1),
                key="ml_dashboard_start"
            )
        with f3:
            custom_end = st.date_input(
                "End Date",
                value=date.today(),
                key="ml_dashboard_end"
            )

        start_date = pd.to_datetime(custom_start)
        end_date = pd.to_datetime(custom_end)

    with f4:
        country_options = ["All"] + sorted([x for x in df["country"].unique().tolist() if x])
        country_filter = st.selectbox("Country", country_options, key="ml_dashboard_country")

    # -------------------------
    # APPLY FILTERS
    # -------------------------
    df_filtered = df.copy()

    if start_date is not None and end_date is not None:
        if start_date > end_date:
            st.error("Start date cannot be greater than end date.")
            return

        df_filtered = df_filtered[
            (df_filtered["date"].dt.normalize() >= start_date) &
            (df_filtered["date"].dt.normalize() <= end_date)
        ]

    if country_filter != "All":
        df_filtered = df_filtered[df_filtered["country"] == country_filter]

    if df_filtered.empty:
        st.warning("No Mercado Libre orders found for the selected filters.")
        return

    # -------------------------
    # SELECTED PERIOD SNAPSHOT
    # -------------------------
    st.markdown('<div class="section-title">Selected Period Snapshot</div>', unsafe_allow_html=True)

    total_revenue = df_filtered["revenue"].sum()
    total_net = df_filtered["net_amount"].sum()
    total_orders = df_filtered["order_id"].nunique()
    total_units = df_filtered["units"].sum()
    avg_order_value = total_revenue / total_orders if total_orders > 0 else 0

    c1, c2, c3, c4, c5 = st.columns(5)

    with c1:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Total Revenue</div>
                <div class="kpi-value">${total_revenue:,.2f}</div>
            </div>
        """, unsafe_allow_html=True)

    with c2:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Total Net</div>
                <div class="kpi-value">${total_net:,.2f}</div>
            </div>
        """, unsafe_allow_html=True)

    with c3:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Total Orders</div>
                <div class="kpi-value">{total_orders:,}</div>
            </div>
        """, unsafe_allow_html=True)

    with c4:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Total Units</div>
                <div class="kpi-value">{int(total_units):,}</div>
            </div>
        """, unsafe_allow_html=True)

    with c5:
        st.markdown(f"""
            <div class="kpi-card">
                <div class="kpi-label">Average Order Value</div>
                <div class="kpi-value">${avg_order_value:,.2f}</div>
            </div>
        """, unsafe_allow_html=True)

    st.markdown("##")

    # -------------------------
    # DAILY SALES SUMMARY
    # -------------------------
    st.markdown('<div class="section-title">Daily Sales Trend</div>', unsafe_allow_html=True)

    daily_summary = (
        df_filtered.dropna(subset=["date"])
        .groupby(df_filtered["date"].dt.date)
        .agg(
            orders=("order_id", "nunique"),
            units=("units", "sum"),
            revenue=("revenue", "sum"),
            net=("net_amount", "sum")
        )
        .reset_index()
    )

    daily_summary.columns = ["date", "orders", "units", "revenue", "net"]
    daily_summary = daily_summary.sort_values("date", ascending=True).reset_index(drop=True)

    fig_daily = px.line(
        daily_summary,
        x="date",
        y="revenue",
        markers=True,
        title="Daily Revenue Trend"
    )
    fig_daily.update_layout(
        template="plotly_white",
        height=400,
        title_font_size=18,
        xaxis_title="Date",
        yaxis_title="Revenue"
    )

    st.plotly_chart(fig_daily, use_container_width=True)

    st.markdown("### Daily Sales Table")
    display_daily = daily_summary.copy()
    display_daily["revenue"] = display_daily["revenue"].round(2)
    display_daily["net"] = display_daily["net"].round(2)

    st.dataframe(
        display_daily,
        use_container_width=True,
        hide_index=True
    )

    st.markdown("##")

    # -------------------------
    # TOP SKUS
    # -------------------------
    sku_summary = (
        df_filtered.groupby("sku", dropna=False)
        .agg(
            orders=("order_id", "nunique"),
            units_sold=("units", "sum"),
            revenue=("revenue", "sum"),
            net=("net_amount", "sum")
        )
        .reset_index()
    )

    left, right = st.columns(2)

    with left:
        top_skus_units = (
            sku_summary
            .sort_values(["units_sold", "revenue"], ascending=[False, False])
            .head(10)
            .reset_index(drop=True)
        )

        top_skus_units["revenue"] = top_skus_units["revenue"].round(2)
        top_skus_units["net"] = top_skus_units["net"].round(2)

        st.subheader("Top 10 SKUs by Units")
        st.dataframe(
            top_skus_units[["sku", "orders", "units_sold", "revenue", "net"]],
            use_container_width=True,
            hide_index=True
        )

    with right:
        top_skus_revenue = (
            sku_summary
            .sort_values(["revenue", "units_sold"], ascending=[False, False])
            .head(10)
            .reset_index(drop=True)
        )

        top_skus_revenue["revenue"] = top_skus_revenue["revenue"].round(2)
        top_skus_revenue["net"] = top_skus_revenue["net"].round(2)

        st.subheader("Top 10 SKUs by Revenue")
        st.dataframe(
            top_skus_revenue[["sku", "orders", "units_sold", "revenue", "net"]],
            use_container_width=True,
            hide_index=True
        )

    st.markdown("##")

    # -------------------------
    # ORDER DETAILS
    # -------------------------
    st.subheader("Orders Detail")

    display_df = df_filtered.copy()
    display_df = display_df.sort_values(["date", "order_id"], ascending=[False, False])

    display_df["date"] = pd.to_datetime(display_df["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    display_df["revenue"] = pd.to_numeric(display_df["revenue"], errors="coerce").fillna(0).round(2)
    display_df["net_amount"] = pd.to_numeric(display_df["net_amount"], errors="coerce").fillna(0).round(2)

    detail_cols = [
        "date",
        "order_id",
        "pack_id",
        "sku",
        "units",
        "revenue",
        "net_amount",
        "country",
        "status",
        "billing_month"
    ]
    detail_cols = [c for c in detail_cols if c in display_df.columns]

    st.dataframe(
        display_df[detail_cols].head(100),
        use_container_width=True,
        hide_index=True
    )