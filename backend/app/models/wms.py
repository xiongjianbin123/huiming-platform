from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey, UniqueConstraint, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database_wms import WmsBase


class WmsProduct(WmsBase):
    __tablename__ = "wms_products"

    id = Column(Integer, primary_key=True, index=True)
    barcode = Column(String(64), unique=True, nullable=True, index=True)
    sku = Column(String(64), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    category = Column(String(100), nullable=True)
    subcategory = Column(String(100), nullable=True)
    brand = Column(String(100), nullable=True)
    supplier = Column(String(255), nullable=True)
    purchase_date = Column(String(20), nullable=True)
    location = Column(String(255), nullable=True)
    ownership = Column(String(50), nullable=True)
    unit = Column(String(20), default="台")
    unit_price = Column(Float, nullable=True)
    spec_params = Column(Text, nullable=True)
    project = Column(String(255), nullable=True)
    remark = Column(Text, nullable=True)
    min_stock = Column(Integer, default=0)
    max_stock = Column(Integer, nullable=True)
    enable_serial = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())

    inventory = relationship("WmsInventory", back_populates="product")
    inbound_items = relationship("WmsInboundItem", back_populates="product")
    outbound_items = relationship("WmsOutboundItem", back_populates="product")
    serials = relationship("WmsSerialNumber", back_populates="product")
    transactions = relationship("WmsStockTransaction", back_populates="product")


class WmsWarehouse(WmsBase):
    __tablename__ = "wms_warehouses"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(32), unique=True, nullable=True, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(50), nullable=True)
    province = Column(String(50), nullable=True)
    city = Column(String(50), nullable=True)
    district = Column(String(50), nullable=True)
    address = Column(String(255), nullable=True)
    manager = Column(String(50), nullable=True)
    phone = Column(String(20), nullable=True)
    is_active = Column(Boolean, default=True)
    remark = Column(Text, nullable=True)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, server_default=func.now())

    inventory = relationship("WmsInventory", back_populates="warehouse")
    inbound_items = relationship("WmsInboundItem", back_populates="warehouse")
    outbound_items = relationship("WmsOutboundItem", back_populates="warehouse")
    transactions = relationship("WmsStockTransaction", back_populates="warehouse")
    serials = relationship("WmsSerialNumber", back_populates="warehouse")


class WmsInventory(WmsBase):
    __tablename__ = "wms_inventory"
    __table_args__ = (UniqueConstraint("product_id", "warehouse_id"),)

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    quantity = Column(Integer, default=0)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    product = relationship("WmsProduct", back_populates="inventory")
    warehouse = relationship("WmsWarehouse", back_populates="inventory")


class WmsInboundOrder(WmsBase):
    __tablename__ = "wms_inbound_orders"

    id = Column(Integer, primary_key=True, index=True)
    order_no = Column(String(32), unique=True, nullable=False, index=True)
    supplier = Column(String(255), nullable=True)
    operator = Column(String(100), nullable=True)
    status = Column(String(20), default="draft")
    remark = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    status_changed_at = Column(DateTime, nullable=True)

    items = relationship("WmsInboundItem", back_populates="order", cascade="all, delete-orphan")


class WmsInboundItem(WmsBase):
    __tablename__ = "wms_inbound_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("wms_inbound_orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    quantity = Column(Integer, default=1)
    serial_no = Column(String(128), nullable=True)
    inbound_at = Column(DateTime, nullable=True)

    order = relationship("WmsInboundOrder", back_populates="items")
    product = relationship("WmsProduct", back_populates="inbound_items")
    warehouse = relationship("WmsWarehouse", back_populates="inbound_items")


class WmsOutboundOrder(WmsBase):
    __tablename__ = "wms_outbound_orders"

    id = Column(Integer, primary_key=True, index=True)
    order_no = Column(String(32), unique=True, nullable=False, index=True)
    customer = Column(String(255), nullable=True)
    operator = Column(String(100), nullable=True)
    status = Column(String(20), default="draft")
    remark = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    submitted_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    submission_no = Column(Integer, default=0)
    status_changed_at = Column(DateTime, nullable=True)

    items = relationship("WmsOutboundItem", back_populates="order", cascade="all, delete-orphan")
    approvals = relationship("WmsOutboundApproval", back_populates="order", cascade="all, delete-orphan")


class WmsOutboundItem(WmsBase):
    __tablename__ = "wms_outbound_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("wms_outbound_orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    quantity = Column(Integer, default=1)
    serial_no = Column(String(128), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    outbound_at = Column(DateTime, nullable=True)

    order = relationship("WmsOutboundOrder", back_populates="items")
    product = relationship("WmsProduct", back_populates="outbound_items")
    warehouse = relationship("WmsWarehouse", back_populates="outbound_items")


class WmsSerialNumber(WmsBase):
    __tablename__ = "wms_serial_numbers"

    id = Column(Integer, primary_key=True, index=True)
    serial_no = Column(String(128), unique=True, nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    status = Column(String(20), default="in_stock")
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    product = relationship("WmsProduct", back_populates="serials")
    warehouse = relationship("WmsWarehouse", back_populates="serials")


class WmsStockTransaction(WmsBase):
    __tablename__ = "wms_stock_transactions"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    type = Column(String(20), nullable=False)
    quantity = Column(Integer, nullable=False)
    balance = Column(Integer, nullable=False)
    reference_id = Column(Integer, nullable=True)
    operator = Column(String(100), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    product = relationship("WmsProduct", back_populates="transactions")
    warehouse = relationship("WmsWarehouse", back_populates="transactions")


class WmsUser(WmsBase):
    __tablename__ = "wms_users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    display_name = Column(String(100), nullable=False)
    is_admin = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())


class WmsSession(WmsBase):
    __tablename__ = "wms_sessions"

    id = Column(Integer, primary_key=True, index=True)
    token = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=False)
    created_at = Column(DateTime, server_default=func.now())
    expires_at = Column(DateTime, nullable=False)


class WmsApprovalChainStep(WmsBase):
    __tablename__ = "wms_approval_chain_steps"

    id = Column(Integer, primary_key=True, index=True)
    step_order = Column(Integer, unique=True, nullable=False)
    label = Column(String(50), nullable=False)
    approver_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=False)
    is_active = Column(Boolean, default=True)

    approver = relationship("WmsUser")


class WmsOutboundApproval(WmsBase):
    __tablename__ = "wms_outbound_approvals"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("wms_outbound_orders.id"), nullable=False)
    submission_no = Column(Integer, nullable=False)
    step_order = Column(Integer, nullable=False)
    step_label = Column(String(50), nullable=False)
    required_approver_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=False)
    status = Column(String(20), default="pending")
    actor_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    comment = Column(Text, nullable=True)
    acted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    order = relationship("WmsOutboundOrder", back_populates="approvals")
    required_approver = relationship("WmsUser", foreign_keys=[required_approver_user_id])
    actor = relationship("WmsUser", foreign_keys=[actor_user_id])


class WmsTransferOrder(WmsBase):
    __tablename__ = "wms_transfer_orders"

    id = Column(Integer, primary_key=True, index=True)
    order_no = Column(String(32), unique=True, nullable=False, index=True)
    from_warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    to_warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    status = Column(String(20), default="draft")
    operator = Column(String(100), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    submitted_at = Column(DateTime, nullable=True)
    submitted_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    confirmed_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    remark = Column(Text, nullable=True)

    from_warehouse = relationship("WmsWarehouse", foreign_keys=[from_warehouse_id])
    to_warehouse = relationship("WmsWarehouse", foreign_keys=[to_warehouse_id])
    items = relationship("WmsTransferItem", back_populates="order", cascade="all, delete-orphan")


class WmsTransferItem(WmsBase):
    __tablename__ = "wms_transfer_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("wms_transfer_orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    quantity = Column(Integer, default=1)
    serial_no = Column(String(128), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    order = relationship("WmsTransferOrder", back_populates="items")
    product = relationship("WmsProduct")


class WmsWriteoffOrder(WmsBase):
    __tablename__ = "wms_writeoff_orders"

    id = Column(Integer, primary_key=True, index=True)
    order_no = Column(String(32), unique=True, nullable=False, index=True)
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    writeoff_type = Column(String(20), nullable=False)  # scrap | loss
    status = Column(String(20), default="draft")
    operator = Column(String(100), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    submitted_at = Column(DateTime, nullable=True)
    submitted_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    confirmed_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejected_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    reject_comment = Column(Text, nullable=True)
    remark = Column(Text, nullable=True)

    warehouse = relationship("WmsWarehouse")
    items = relationship("WmsWriteoffItem", back_populates="order", cascade="all, delete-orphan")


class WmsWriteoffItem(WmsBase):
    __tablename__ = "wms_writeoff_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("wms_writeoff_orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    quantity = Column(Integer, default=1)
    serial_no = Column(String(128), nullable=True)
    unit_price_snapshot = Column(Float, nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    order = relationship("WmsWriteoffOrder", back_populates="items")
    product = relationship("WmsProduct")


class WmsStocktakeSession(WmsBase):
    __tablename__ = "wms_stocktake_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_no = Column(String(32), unique=True, nullable=False, index=True)
    warehouse_id = Column(Integer, ForeignKey("wms_warehouses.id"), nullable=False)
    status = Column(String(20), default="draft")
    stocktake_type = Column(String(20), nullable=False, default="monthly")
    operator = Column(String(100), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    submitted_at = Column(DateTime, nullable=True)
    submitted_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    confirmed_by_user_id = Column(Integer, ForeignKey("wms_users.id"), nullable=True)
    remark = Column(Text, nullable=True)

    warehouse = relationship("WmsWarehouse")
    quantity_lines = relationship("WmsStocktakeQuantityLine", back_populates="session", cascade="all, delete-orphan")
    serial_lines = relationship("WmsStocktakeSerialLine", back_populates="session", cascade="all, delete-orphan")


class WmsStocktakeQuantityLine(WmsBase):
    __tablename__ = "wms_stocktake_quantity_lines"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("wms_stocktake_sessions.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    system_quantity = Column(Integer, nullable=False)
    counted_quantity = Column(Integer, nullable=True)
    counted_at = Column(DateTime, nullable=True)
    reason = Column(Text, nullable=True)
    reviewed = Column(Boolean, default=False)

    session = relationship("WmsStocktakeSession", back_populates="quantity_lines")
    product = relationship("WmsProduct")


class WmsStocktakeSerialLine(WmsBase):
    __tablename__ = "wms_stocktake_serial_lines"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("wms_stocktake_sessions.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("wms_products.id"), nullable=False)
    serial_id = Column(Integer, ForeignKey("wms_serial_numbers.id"), nullable=False)
    serial_no = Column(String(128), nullable=False)
    scanned = Column(Boolean, default=False)
    scanned_at = Column(DateTime, nullable=True)
    reason = Column(Text, nullable=True)
    reviewed = Column(Boolean, default=False)

    session = relationship("WmsStocktakeSession", back_populates="serial_lines")
    product = relationship("WmsProduct")
    serial = relationship("WmsSerialNumber")
