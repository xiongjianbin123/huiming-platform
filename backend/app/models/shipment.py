"""Immutable physical-delivery ledger; stock is accounted by original dispatch receipts."""
from sqlalchemy import Column, Integer, String, Text, ForeignKey
from app.database import Base


class ShipmentBox(Base):
    __tablename__ = 'shipment_box'
    id = Column(Integer, primary_key=True)
    request_key = Column(String(36), nullable=False, unique=True)
    box_number = Column(String(120), nullable=False, unique=True)
    order_id = Column(Integer, nullable=False, index=True)
    dispatch_id = Column(Integer, nullable=False, index=True)
    package_id = Column(Integer, nullable=False, index=True)
    creator_id = Column(Integer, nullable=False)
    payload = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)


class ShipmentEvent(Base):
    __tablename__ = 'shipment_event'
    id = Column(Integer, primary_key=True)
    request_key = Column(String(36), nullable=False, unique=True)
    box_id = Column(Integer, ForeignKey('shipment_box.id'), nullable=False, index=True)
    action = Column(String(40), nullable=False)
    actor_id = Column(Integer, nullable=False)
    payload = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)


class ShipmentReservation(Base):
    __tablename__ = 'shipment_reservation'
    serial = Column(String(100), primary_key=True)
    box_id = Column(Integer, ForeignKey('shipment_box.id'), nullable=False, index=True)


class ShipmentBatch(Base):
    __tablename__ = 'shipment_batch'
    id = Column(Integer, primary_key=True)
    request_key = Column(String(36), nullable=False, unique=True)
    operation = Column(String(24), nullable=False)
    creator_id = Column(Integer, nullable=False)
    payload = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)
