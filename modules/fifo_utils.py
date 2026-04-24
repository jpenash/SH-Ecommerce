import streamlit as st
from sqlalchemy import text
from db import engine


def run_fifo_allocation_core(marketplace=None):
    allocated_orders = 0
    skipped_orders = 0
    partial_orders = 0

    with engine.begin() as conn:
        # ---------------------------------
        # 1) Traer solo órdenes sin allocation
        # ---------------------------------
        if marketplace:
            orders_query = text("""
                SELECT
                    o.id,
                    o.order_id,
                    o.marketplace,
                    o.sku,
                    o.units,
                    o.date
                FROM orders o
                LEFT JOIN (
                    SELECT DISTINCT marketplace, order_id, sku
                    FROM inventory_allocations
                ) ia
                    ON o.marketplace = ia.marketplace
                   AND o.order_id = ia.order_id
                   AND o.sku = ia.sku
                WHERE o.marketplace = :marketplace
                  AND ia.order_id IS NULL
                ORDER BY o.date ASC NULLS LAST, o.id ASC
            """)
            orders = conn.execute(
                orders_query,
                {"marketplace": marketplace}
            ).mappings().all()
        else:
            orders_query = text("""
                SELECT
                    o.id,
                    o.order_id,
                    o.marketplace,
                    o.sku,
                    o.units,
                    o.date
                FROM orders o
                LEFT JOIN (
                    SELECT DISTINCT marketplace, order_id, sku
                    FROM inventory_allocations
                ) ia
                    ON o.marketplace = ia.marketplace
                   AND o.order_id = ia.order_id
                   AND o.sku = ia.sku
                WHERE ia.order_id IS NULL
                ORDER BY o.date ASC NULLS LAST, o.id ASC
            """)
            orders = conn.execute(orders_query).mappings().all()

        if not orders:
            return {
                "allocated_orders": 0,
                "skipped_orders": 0,
                "partial_orders": 0
            }

        # ---------------------------------
        # 2) Traer receipts con stock disponible
        # ---------------------------------
        if marketplace:
            receipts_query = text("""
                SELECT
                    id,
                    sku,
                    marketplace,
                    remaining_quantity,
                    cost_per_unit,
                    received_date
                FROM inventory_receipts
                WHERE remaining_quantity > 0
                  AND marketplace = :marketplace
                ORDER BY received_date ASC NULLS LAST, id ASC
            """)
            receipts = conn.execute(
                receipts_query,
                {"marketplace": marketplace}
            ).mappings().all()
        else:
            receipts_query = text("""
                SELECT
                    id,
                    sku,
                    marketplace,
                    remaining_quantity,
                    cost_per_unit,
                    received_date
                FROM inventory_receipts
                WHERE remaining_quantity > 0
                ORDER BY received_date ASC NULLS LAST, id ASC
            """)
            receipts = conn.execute(receipts_query).mappings().all()

        # ---------------------------------
        # 3) Organizar receipts por marketplace + sku
        # ---------------------------------
        receipts_by_key = {}

        for r in receipts:
            sku = str(r["sku"]).strip() if r["sku"] is not None else ""
            mp = str(r["marketplace"]).strip() if r["marketplace"] is not None else ""

            key = (mp, sku)
            receipts_by_key.setdefault(key, []).append({
                "id": r["id"],
                "remaining_quantity": float(r["remaining_quantity"] or 0),
                "cost_per_unit": float(r["cost_per_unit"] or 0),
            })

        allocations_to_insert = []
        receipts_to_update = {}

        # ---------------------------------
        # 4) FIFO allocation
        # ---------------------------------
        for order in orders:
            marketplace_val = str(order["marketplace"]).strip() if order["marketplace"] is not None else ""
            sku = str(order["sku"]).strip() if order["sku"] is not None else ""
            units = float(order["units"] or 0)

            if not sku or units <= 0:
                skipped_orders += 1
                continue

            qty_to_allocate = units
            key = (marketplace_val, sku)
            sku_receipts = receipts_by_key.get(key, [])

            if not sku_receipts:
                partial_orders += 1
                continue

            allocated_this_order = 0

            for receipt in sku_receipts:
                available = float(receipt["remaining_quantity"] or 0)

                if available <= 0:
                    continue

                allocate_qty = min(qty_to_allocate, available)

                if allocate_qty <= 0:
                    continue

                allocations_to_insert.append({
                    "marketplace": marketplace_val,
                    "order_id": order["order_id"],
                    "sku": sku,
                    "receipt_id": receipt["id"],
                    "quantity_allocated": allocate_qty,
                    "cost_per_unit": receipt["cost_per_unit"]
                })

                receipt["remaining_quantity"] -= allocate_qty
                receipts_to_update[receipt["id"]] = receipt["remaining_quantity"]

                qty_to_allocate -= allocate_qty
                allocated_this_order += allocate_qty

                if qty_to_allocate <= 0:
                    break

            if allocated_this_order == units:
                allocated_orders += 1
            else:
                partial_orders += 1

        # ---------------------------------
        # 5) Insert masivo en inventory_allocations
        # ---------------------------------
        if allocations_to_insert:
            insert_query = text("""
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
                    NOW()
                )
            """)
            conn.execute(insert_query, allocations_to_insert)

        # ---------------------------------
        # 6) Actualizar remaining_quantity
        # ---------------------------------
        if receipts_to_update:
            update_query = text("""
                UPDATE inventory_receipts
                SET remaining_quantity = :remaining_quantity
                WHERE id = :id
            """)

            update_rows = [
                {"id": receipt_id, "remaining_quantity": remaining_qty}
                for receipt_id, remaining_qty in receipts_to_update.items()
            ]

            conn.execute(update_query, update_rows)

    return {
        "allocated_orders": allocated_orders,
        "skipped_orders": skipped_orders,
        "partial_orders": partial_orders
    }


def run_fifo_after_import(marketplace_name):
    fifo_result = run_fifo_allocation_core(marketplace=marketplace_name)

    st.success(
        f"FIFO processed for {marketplace_name} -> "
        f"Allocated: {fifo_result['allocated_orders']} | "
        f"Skipped: {fifo_result['skipped_orders']} | "
        f"Partial: {fifo_result['partial_orders']}"
    )