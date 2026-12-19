from sqlalchemy import Column, Integer, String, Text, UniqueConstraint
from app.database import Base


class MaterialIssueReceipt(Base):
    __tablename__ = 'material_issue_receipt'
    __table_args__ = (UniqueConstraint('requisition_id'), UniqueConstraint('request_key'))
    id = Column(Integer, primary_key=True)
    requisition_id = Column(Integer, nullable=False, index=True)
    request_key = Column(String(36), nullable=False)
    payload = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)


class MaterialRequisitionEvent(Base):
    __tablename__ = 'material_requisition_event'
    id = Column(Integer, primary_key=True)
    requisition_id = Column(Integer, nullable=False, index=True)
    action = Column(String(30), nullable=False)
    payload = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)


class MaterialReturnReceipt(Base):
    __tablename__ = 'material_return_receipt'
    __table_args__ = (UniqueConstraint('request_key'), UniqueConstraint('document_number'))
    id = Column(Integer, primary_key=True)
    requisition_id = Column(Integer, nullable=False, index=True)
    issue_receipt_id = Column(Integer, nullable=False)
    request_key = Column(String(36), nullable=False)
    document_number = Column(String(80), nullable=False)
    payload = Column(Text, nullable=False)
    fingerprint = Column(String(64), nullable=False)
