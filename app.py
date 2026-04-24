import streamlit as st
from textwrap import dedent
from db import test_connection, create_orders_table

# Amazon modules
from modules.amazon.orders_import import show_amazon_orders_import
from modules.amazon.orders_viewer import show_orders_viewer
from modules.amazon.dashboard import show_amazon_dashboard
from modules.amazon.inventory_health import show_amazon_inventory_health
from modules.amazon.sku_performance import show_amazon_sku_performance

# Inventory modules
from modules.inventory.inventory_receipts import show_inventory_receipts
from modules.inventory.inventory_stock import show_inventory_stock
from modules.inventory.fifo_profit import show_fifo_profit

# Mercado Libre modules
from modules.mercadolibre.orders_import import show_mercadolibre_orders_import
from modules.mercadolibre.orders_viewer import show_mercadolibre_orders_viewer
from modules.mercadolibre.dashboard import show_mercadolibre_dashboard
from modules.mercadolibre.inventory_health_dashboard import show_inventory_health_dashboard


# =========================================================
# PAGE CONFIG
# =========================================================
st.set_page_config(
    page_title="SH Americas Ecommerce",
    layout="wide",
    initial_sidebar_state="expanded"
)


# =========================================================
# GLOBAL STYLES
# =========================================================
st.markdown(dedent("""
<style>
/* =========================
   GLOBAL
========================= */
html, body, [class*="css"] {
    font-family: "Inter", "Segoe UI", sans-serif;
}

.stApp {
    background: #f5f7fb;
    color: #0f172a;
}

header[data-testid="stHeader"] {
    background: rgba(245, 247, 251, 0.82);
    backdrop-filter: blur(8px);
}

.block-container {
    max-width: 1450px;
    padding-top: 1.25rem;
    padding-bottom: 2.5rem;
}

/* Reduce weird spacing */
[data-testid="stVerticalBlock"] {
    gap: 0.8rem;
}

/* =========================
   SIDEBAR
========================= */
section[data-testid="stSidebar"] {
    background: #0f172a;
    border-right: 1px solid rgba(255,255,255,0.06);
}

section[data-testid="stSidebar"] * {
    color: #f8fafc !important;
}

section[data-testid="stSidebar"] .stButton > button {
    background: #172033;
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 12px;
    padding: 0.70rem 0.9rem;
    text-align: left;
    width: 100%;
    font-weight: 600;
    box-shadow: none;
    transition: all 0.15s ease;
}

section[data-testid="stSidebar"] .stButton > button:hover {
    background: #1e293b;
    border-color: rgba(255,255,255,0.16);
}

section[data-testid="stSidebar"] .stButton > button:focus {
    outline: none !important;
    box-shadow: none !important;
}

section[data-testid="stSidebar"] [data-testid="stExpander"] {
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 14px;
    overflow: hidden;
}

section[data-testid="stSidebar"] [data-testid="stExpander"] summary {
    font-weight: 700;
}

/* =========================
   TOP BANNER / HERO
========================= */
.hero-card {
    background: linear-gradient(135deg, #ffffff 0%, #f8fbff 100%);
    border: 1px solid #e5e7eb;
    border-radius: 26px;
    padding: 2rem 2rem 1.8rem 2rem;
    box-shadow: 0 12px 30px rgba(15, 23, 42, 0.06);
    margin-bottom: 1rem;
}

.hero-kicker {
    color: #2563eb;
    font-size: 0.88rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin-bottom: 0.4rem;
}

.hero-title {
    color: #0f172a;
    font-size: 3rem;
    line-height: 1.02;
    font-weight: 850;
    letter-spacing: -0.04em;
    margin-bottom: 0.8rem;
}

.hero-subtitle {
    color: #475569;
    font-size: 1.03rem;
    line-height: 1.75;
    max-width: 760px;
    margin-bottom: 1rem;
}

.hero-chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.6rem;
    margin-top: 0.4rem;
}

.hero-chip {
    display: inline-block;
    background: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #dbeafe;
    border-radius: 999px;
    padding: 0.48rem 0.85rem;
    font-size: 0.82rem;
    font-weight: 700;
}

.hero-panel {
    background: linear-gradient(180deg, #f8fafc 0%, #eef4ff 100%);
    border: 1px solid #e2e8f0;
    border-radius: 22px;
    padding: 1.15rem;
    min-height: 300px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.8);
}

.preview-window {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 18px;
    height: 240px;
    padding: 1rem;
    box-shadow: 0 8px 18px rgba(15, 23, 42, 0.06);
}

.preview-top {
    display: flex;
    gap: 0.4rem;
    margin-bottom: 0.9rem;
}

.preview-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: #cbd5e1;
}

.preview-bar {
    background: #e2e8f0;
    height: 16px;
    border-radius: 999px;
    margin-bottom: 0.85rem;
}

.preview-grid {
    display: grid;
    grid-template-columns: 1.2fr 0.8fr;
    gap: 0.8rem;
    height: 150px;
}

.preview-left, .preview-right-top, .preview-right-bottom {
    background: linear-gradient(180deg, #f8fafc 0%, #edf2f7 100%);
    border: 1px solid #e2e8f0;
    border-radius: 14px;
}

.preview-right {
    display: grid;
    grid-template-rows: 1fr 1fr;
    gap: 0.8rem;
}

.preview-footer {
    margin-top: 0.85rem;
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.7rem;
}

.preview-mini {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    height: 44px;
}

/* =========================
   SECTION HEADERS
========================= */
.section-title {
    font-size: 1.6rem;
    font-weight: 800;
    color: #0f172a;
    margin-top: 0.35rem;
    margin-bottom: 0.2rem;
    letter-spacing: -0.03em;
}

.section-subtitle {
    color: #64748b;
    font-size: 0.98rem;
    margin-bottom: 0.8rem;
}

/* =========================
   CARDS
========================= */
.clean-card {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 22px;
    padding: 1.25rem;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.05);
    min-height: 185px;
}

.clean-card-icon {
    width: 44px;
    height: 44px;
    border-radius: 14px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: #eff6ff;
    color: #2563eb;
    font-size: 1.25rem;
    margin-bottom: 0.85rem;
}

.clean-card-title {
    font-size: 1.15rem;
    font-weight: 800;
    color: #0f172a;
    margin-bottom: 0.45rem;
}

.clean-card-text {
    color: #64748b;
    font-size: 0.95rem;
    line-height: 1.7;
}

.quick-card {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 22px;
    padding: 1.2rem;
    box-shadow: 0 8px 20px rgba(15, 23, 42, 0.05);
    min-height: 215px;
}

.quick-card-title {
    font-size: 1.22rem;
    font-weight: 800;
    color: #0f172a;
    margin-bottom: 0.5rem;
}

.quick-card-text {
    color: #64748b;
    font-size: 0.95rem;
    line-height: 1.7;
    margin-bottom: 0.8rem;
}

.quick-bullet {
    color: #334155;
    font-size: 0.92rem;
    margin-bottom: 0.35rem;
}

/* =========================
   BANDS / SMALL PANELS
========================= */
.soft-band {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 22px;
    padding: 1.25rem;
    box-shadow: 0 8px 20px rgba(15, 23, 42, 0.04);
}

.tag-grid {
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    gap: 0.8rem;
}

.tag-box {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 16px;
    padding: 1rem 0.8rem;
    text-align: center;
    font-size: 0.95rem;
    font-weight: 700;
    color: #0f172a;
}

/* =========================
   BUTTONS
========================= */
.stButton > button {
    border-radius: 12px;
    padding: 0.68rem 1rem;
    border: 1px solid #dbe4f0;
    background: #ffffff;
    color: #0f172a;
    font-weight: 650;
    transition: all 0.15s ease;
}

.stButton > button:hover {
    border-color: #93c5fd;
    color: #1d4ed8;
    background: #f8fbff;
}

.stButton > button:focus {
    outline: none !important;
    box-shadow: none !important;
}

/* =========================
   ALERTS / INFO BOXES
========================= */
[data-testid="stAlert"] {
    border-radius: 16px !important;
    border: 1px solid #e5e7eb !important;
}

/* =========================
   DATAFRAMES / TABLES / INPUTS
========================= */
div[data-testid="stDataFrame"],
div[data-testid="stTable"] {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 18px;
    padding: 0.35rem;
    box-shadow: 0 8px 18px rgba(15, 23, 42, 0.04);
    overflow: hidden;
}

[data-testid="stDataFrameResizable"] {
    border-radius: 14px !important;
}

div[data-baseweb="select"] > div,
div[data-baseweb="input"] > div,
div[data-baseweb="textarea"] > div,
div[data-testid="stDateInput"] > div,
div[data-testid="stNumberInput"] > div {
    border-radius: 12px !important;
}

input, textarea {
    border-radius: 12px !important;
}

/* Tabs */
button[data-baseweb="tab"] {
    border-radius: 12px 12px 0 0 !important;
}

/* Expanders in main page */
[data-testid="stExpander"] {
    border: 1px solid #e5e7eb;
    border-radius: 16px;
    overflow: hidden;
    background: #ffffff;
}

/* =========================
   SPACING UTILITIES
========================= */
.top-gap-sm {
    height: 0.3rem;
}

.top-gap-md {
    height: 0.8rem;
}

/* =========================
   RESPONSIVE
========================= */
@media (max-width: 1200px) {
    .tag-grid {
        grid-template-columns: repeat(3, 1fr);
    }

    .hero-title {
        font-size: 2.4rem;
    }
}

@media (max-width: 900px) {
    .tag-grid {
        grid-template-columns: repeat(2, 1fr);
    }

    .hero-title {
        font-size: 2rem;
    }

    .hero-card {
        padding: 1.4rem;
    }

    .preview-grid {
        grid-template-columns: 1fr;
        height: auto;
    }
}
</style>
"""), unsafe_allow_html=True)


# =========================================================
# DB CHECK
# =========================================================
try:
    test_connection()
    create_orders_table()
except Exception as e:
    st.error(f"Database connection failed: {e}")


# =========================================================
# SESSION STATE
# =========================================================
if "section" not in st.session_state:
    st.session_state.section = "Home"


# =========================================================
# SIDEBAR
# =========================================================
st.sidebar.title("Navigation")
st.sidebar.caption("Current section")
st.sidebar.info(st.session_state.section)

if st.sidebar.button("🏠 Home", use_container_width=True):
    st.session_state.section = "Home"
    st.rerun()

with st.sidebar.expander("📦 Inventory", expanded=True):
    if st.button("➕ Inventory Receipts", key="inventory_receipts", use_container_width=True):
        st.session_state.section = "Inventory Receipts"
        st.rerun()

    if st.button("📋 Inventory Stock", key="inventory_stock", use_container_width=True):
        st.session_state.section = "Inventory Stock"
        st.rerun()

    if st.button("💸 FIFO Allocation", key="fifo_profit", use_container_width=True):
        st.session_state.section = "FIFO Profit"
        st.rerun()

with st.sidebar.expander("🛒 Amazon", expanded=True):
    if st.button("📊 Sales Dashboard", key="amazon_sales_dashboard", use_container_width=True):
        st.session_state.section = "Amazon Sales Dashboard"
        st.rerun()

    if st.button("🏷️ SKU Performance", key="amazon_sku_performance", use_container_width=True):
        st.session_state.section = "Amazon SKU Performance"
        st.rerun()

    if st.button("📥 Orders Import", key="amazon_orders_import", use_container_width=True):
        st.session_state.section = "Amazon Orders Import"
        st.rerun()

    if st.button("👁 Orders Viewer", key="amazon_orders_viewer", use_container_width=True):
        st.session_state.section = "Amazon Orders Viewer"
        st.rerun()

    if st.button("📦 Inventory Health", key="amazon_inventory_health", use_container_width=True):
        st.session_state.section = "Amazon Inventory Health"
        st.rerun()

with st.sidebar.expander("🟡 Mercado Libre", expanded=True):
    if st.button("📊 Sales Dashboard", key="ml_sales_dashboard", use_container_width=True):
        st.session_state.section = "ML Sales Dashboard"
        st.rerun()

    if st.button("📥 Orders Import", key="ml_orders_import", use_container_width=True):
        st.session_state.section = "ML Orders Import"
        st.rerun()

    if st.button("👁 Orders Viewer", key="ml_orders_viewer", use_container_width=True):
        st.session_state.section = "ML Orders Viewer"
        st.rerun()

    if st.button("📦 Inventory Health", key="ml_inventory_health", use_container_width=True):
        st.session_state.section = "ML Inventory Health"
        st.rerun()


section = st.session_state.section


# =========================================================
# HOME
# =========================================================
if section == "Home":
    left, right = st.columns([1.35, 0.85], gap="large")

    with left:
        st.markdown("""
        <div class="hero-card">
            <div class="hero-kicker">SH Americas Ecommerce</div>
            <div class="hero-title">A cleaner way to manage your ecommerce operation</div>
            <div class="hero-subtitle">
                Centralize orders, inventory, stock health and marketplace performance in one
                workspace designed for daily operations, fast navigation and better visibility.
            </div>
            <div class="hero-chip-row">
                <span class="hero-chip">Amazon</span>
                <span class="hero-chip">Mercado Libre</span>
                <span class="hero-chip">Inventory Control</span>
                <span class="hero-chip">FIFO Allocation</span>
                <span class="hero-chip">Operational Reporting</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

    with right:
        st.markdown("""
        <div class="hero-panel">
            <div class="preview-window">
                <div class="preview-top">
                    <div class="preview-dot"></div>
                    <div class="preview-dot"></div>
                    <div class="preview-dot"></div>
                </div>
                <div class="preview-bar"></div>
                <div class="preview-grid">
                    <div class="preview-left"></div>
                    <div class="preview-right">
                        <div class="preview-right-top"></div>
                        <div class="preview-right-bottom"></div>
                    </div>
                </div>
                <div class="preview-footer">
                    <div class="preview-mini"></div>
                    <div class="preview-mini"></div>
                    <div class="preview-mini"></div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown('<div class="section-title">Core capabilities</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-subtitle">The main operational areas available inside the system.</div>', unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4, gap="large")

    with c1:
        st.markdown("""
        <div class="clean-card">
            <div class="clean-card-icon">📦</div>
            <div class="clean-card-title">Inventory</div>
            <div class="clean-card-text">
                Track receipts, available stock and inventory flow in a cleaner,
                easier-to-read operational environment.
            </div>
        </div>
        """, unsafe_allow_html=True)

    with c2:
        st.markdown("""
        <div class="clean-card">
            <div class="clean-card-icon">📈</div>
            <div class="clean-card-title">Sales Monitoring</div>
            <div class="clean-card-text">
                Review marketplace performance, sales trends and historical activity
                across key periods.
            </div>
        </div>
        """, unsafe_allow_html=True)

    with c3:
        st.markdown("""
        <div class="clean-card">
            <div class="clean-card-icon">🏷️</div>
            <div class="clean-card-title">SKU Performance</div>
            <div class="clean-card-text">
                Identify top-selling SKUs by units and compare products that generate
                the strongest revenue contribution.
            </div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("Open Amazon SKU Performance", key="home_open_amazon_sku_performance", use_container_width=True):
            st.session_state.section = "Amazon SKU Performance"
            st.rerun()

    with c4:
        st.markdown("""
        <div class="clean-card">
            <div class="clean-card-icon">🧠</div>
            <div class="clean-card-title">Inventory Health</div>
            <div class="clean-card-text">
                Monitor low stock, no-sales items, slow movers and coverage issues
                with a more structured layout.
            </div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown('<div class="top-gap-md"></div>', unsafe_allow_html=True)

    st.markdown('<div class="section-title">Connected operation</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-subtitle">Your system can support the main channels and internal workflows you use most.</div>', unsafe_allow_html=True)

    st.markdown("""
    <div class="soft-band">
        <div class="tag-grid">
            <div class="tag-box">Amazon</div>
            <div class="tag-box">Mercado Libre</div>
            <div class="tag-box">Inventory</div>
            <div class="tag-box">FIFO</div>
            <div class="tag-box">Orders</div>
            <div class="tag-box">Reporting</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown('<div class="top-gap-md"></div>', unsafe_allow_html=True)

    st.markdown('<div class="section-title">Quick access</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-subtitle">Jump directly into the main operational modules.</div>', unsafe_allow_html=True)

    q1, q2, q3 = st.columns(3, gap="large")

    with q1:
        st.markdown("""
        <div class="quick-card">
            <div class="quick-card-title">🛒 Amazon</div>
            <div class="quick-card-text">
                Access sales reporting, order imports, order visibility, SKU analysis
                and stock health for Amazon operations.
            </div>
            <div class="quick-bullet">• Sales dashboard</div>
            <div class="quick-bullet">• SKU performance</div>
            <div class="quick-bullet">• Orders import and viewer</div>
            <div class="quick-bullet">• Inventory health</div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("Open Amazon Dashboard", key="home_open_amazon", use_container_width=True):
            st.session_state.section = "Amazon Sales Dashboard"
            st.rerun()

        if st.button("Open Amazon SKU Performance", key="home_open_amazon_sku_perf", use_container_width=True):
            st.session_state.section = "Amazon SKU Performance"
            st.rerun()

    with q2:
        st.markdown("""
        <div class="quick-card">
            <div class="quick-card-title">🟡 Mercado Libre</div>
            <div class="quick-card-text">
                Navigate directly to Mercado Libre sales reporting, order workflows
                and inventory health modules.
            </div>
            <div class="quick-bullet">• Sales dashboard</div>
            <div class="quick-bullet">• Orders import and viewer</div>
            <div class="quick-bullet">• Inventory health</div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("Open Mercado Libre", key="home_open_ml", use_container_width=True):
            st.session_state.section = "ML Sales Dashboard"
            st.rerun()

    with q3:
        st.markdown("""
        <div class="quick-card">
            <div class="quick-card-title">📦 Inventory</div>
            <div class="quick-card-text">
                Manage receipts, available stock and FIFO allocation in one place,
                with a cleaner and more operational layout.
            </div>
            <div class="quick-bullet">• Inventory receipts</div>
            <div class="quick-bullet">• Inventory stock</div>
            <div class="quick-bullet">• FIFO allocation</div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("Open Inventory", key="home_open_inventory", use_container_width=True):
            st.session_state.section = "Inventory Stock"
            st.rerun()

    st.markdown('<div class="top-gap-md"></div>', unsafe_allow_html=True)

    b1, b2, b3, b4, b5, b6, b7 = st.columns(7, gap="small")

    with b1:
        if st.button("Amazon Dashboard", key="home_quick_amz_dash", use_container_width=True):
            st.session_state.section = "Amazon Sales Dashboard"
            st.rerun()

    with b2:
        if st.button("Amazon SKU", key="home_quick_amz_sku_perf", use_container_width=True):
            st.session_state.section = "Amazon SKU Performance"
            st.rerun()

    with b3:
        if st.button("Amazon Health", key="home_quick_amz_health", use_container_width=True):
            st.session_state.section = "Amazon Inventory Health"
            st.rerun()

    with b4:
        if st.button("ML Dashboard", key="home_quick_ml_dash", use_container_width=True):
            st.session_state.section = "ML Sales Dashboard"
            st.rerun()

    with b5:
        if st.button("ML Health", key="home_quick_ml_health", use_container_width=True):
            st.session_state.section = "ML Inventory Health"
            st.rerun()

    with b6:
        if st.button("Stock", key="home_quick_stock", use_container_width=True):
            st.session_state.section = "Inventory Stock"
            st.rerun()

    with b7:
        if st.button("FIFO", key="home_quick_fifo", use_container_width=True):
            st.session_state.section = "FIFO Profit"
            st.rerun()


# =========================================================
# ROUTING
# =========================================================
elif section == "Inventory Receipts":
    show_inventory_receipts()

elif section == "Inventory Stock":
    show_inventory_stock()

elif section == "FIFO Profit":
    show_fifo_profit()

elif section == "Amazon Sales Dashboard":
    show_amazon_dashboard()

elif section == "Amazon SKU Performance":
    show_amazon_sku_performance()

elif section == "Amazon Orders Import":
    show_amazon_orders_import()

elif section == "Amazon Orders Viewer":
    show_orders_viewer()

elif section == "Amazon Inventory Health":
    show_amazon_inventory_health()

elif section == "ML Sales Dashboard":
    show_mercadolibre_dashboard()

elif section == "ML Orders Import":
    show_mercadolibre_orders_import()

elif section == "ML Orders Viewer":
    show_mercadolibre_orders_viewer()

elif section == "ML Inventory Health":
    show_inventory_health_dashboard()