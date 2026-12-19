from sqlalchemy import text


def ensure_wms_schema(engine):
    with engine.connect() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_outbound_orders)"))}
        additions = [
            ("submitted_by_user_id", "INTEGER"),
            ("submitted_at", "DATETIME"),
            ("submission_no", "INTEGER DEFAULT 0"),
            ("reason", "TEXT"),
            ("status_changed_at", "DATETIME"),
        ]
        for name, ddl in additions:
            if name not in cols:
                conn.execute(text(f"ALTER TABLE wms_outbound_orders ADD COLUMN {name} {ddl}"))

        wh_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_warehouses)"))}
        if "sort_order" not in wh_cols:
            conn.execute(text("ALTER TABLE wms_warehouses ADD COLUMN sort_order INTEGER DEFAULT 0"))

        in_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_inbound_orders)"))}
        if "status_changed_at" not in in_cols:
            conn.execute(text("ALTER TABLE wms_inbound_orders ADD COLUMN status_changed_at DATETIME"))

        in_item_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_inbound_items)"))}
        if "inbound_at" not in in_item_cols:
            conn.execute(text("ALTER TABLE wms_inbound_items ADD COLUMN inbound_at DATETIME"))

        out_item_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_outbound_items)"))}
        out_item_additions = [
            ("created_at", "DATETIME"),
            ("outbound_at", "DATETIME"),
        ]
        for name, ddl in out_item_additions:
            if name not in out_item_cols:
                conn.execute(text(f"ALTER TABLE wms_outbound_items ADD COLUMN {name} {ddl}"))

        product_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_products)"))}
        product_additions = [
            ("unit_price", "FLOAT"),
            ("spec_params", "TEXT"),
            ("project", "TEXT"),
            ("remark", "TEXT"),
            ("max_stock", "INTEGER"),
        ]
        for name, ddl in product_additions:
            if name not in product_cols:
                conn.execute(text(f"ALTER TABLE wms_products ADD COLUMN {name} {ddl}"))

        stk_qty_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_stocktake_quantity_lines)"))}
        stk_qty_additions = [("reason", "TEXT"), ("reviewed", "BOOLEAN DEFAULT 0")]
        for name, ddl in stk_qty_additions:
            if name not in stk_qty_cols:
                conn.execute(text(f"ALTER TABLE wms_stocktake_quantity_lines ADD COLUMN {name} {ddl}"))

        stk_serial_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_stocktake_serial_lines)"))}
        stk_serial_additions = [("reason", "TEXT"), ("reviewed", "BOOLEAN DEFAULT 0")]
        for name, ddl in stk_serial_additions:
            if name not in stk_serial_cols:
                conn.execute(text(f"ALTER TABLE wms_stocktake_serial_lines ADD COLUMN {name} {ddl}"))

        stk_session_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(wms_stocktake_sessions)"))}
        if "stocktake_type" not in stk_session_cols:
            conn.execute(text("ALTER TABLE wms_stocktake_sessions ADD COLUMN stocktake_type TEXT DEFAULT 'monthly'"))

        sku_indexes = conn.execute(text("PRAGMA index_list(wms_products)")).fetchall()
        for idx in sku_indexes:
            idx_name, is_unique = idx[1], idx[2]
            if is_unique:
                idx_cols = [r[2] for r in conn.execute(text(f"PRAGMA index_info({idx_name})"))]
                if idx_cols == ["sku"]:
                    conn.execute(text(f"DROP INDEX {idx_name}"))
                    conn.execute(text(f"CREATE INDEX {idx_name} ON wms_products (sku)"))

        conn.commit()
