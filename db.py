import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DB_HOST = os.getenv("DB_HOST")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_PORT = os.getenv("DB_PORT")

if not all([DB_HOST, DB_NAME, DB_USER, DB_PASSWORD, DB_PORT]):
    raise ValueError("Missing one or more database environment variables.")

DATABASE_URL = (
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300
)


def test_connection():
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        return result.scalar()


def create_orders_table():
    query = """
    CREATE TABLE IF NOT EXISTS orders (
        id SERIAL PRIMARY KEY,
        date TIMESTAMP NULL,
        marketplace TEXT NULL,
        order_id TEXT NULL,
        sku TEXT NULL,
        units INTEGER NULL,
        revenue NUMERIC NULL,
        sales_order TEXT NULL,
        invoice_number TEXT NULL,
        country TEXT NULL,
        description TEXT NULL,
        net_amount NUMERIC NULL,
        status TEXT NULL,
        pack_id TEXT NULL,
        billing_month TEXT NULL
    );
    """
    with engine.begin() as conn:
        conn.execute(text(query))


def get_orders_columns():
    query = """
    SELECT
        column_name,
        data_type,
        is_nullable
    FROM information_schema.columns
    WHERE table_name = 'orders'
    ORDER BY ordinal_position;
    """
    with engine.connect() as conn:
        result = conn.execute(text(query))
        return result.fetchall()