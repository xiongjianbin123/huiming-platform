from sqlalchemy import Column, Integer, String, Text, UniqueConstraint
from app.database import Base


class StockDocumentEvent(Base):
    __tablename__='stock_document_event'
    id=Column(Integer,primary_key=True)
    kind=Column(String(20),nullable=False,index=True)
    document_id=Column(Integer,nullable=False,index=True)
    action=Column(String(30),nullable=False)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)


class StockDocumentReceipt(Base):
    __tablename__='stock_document_receipt'
    __table_args__=(UniqueConstraint('kind','document_id'),UniqueConstraint('request_key'))
    id=Column(Integer,primary_key=True)
    kind=Column(String(20),nullable=False,index=True)
    document_id=Column(Integer,nullable=False,index=True)
    request_key=Column(String(36),nullable=False)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)


class StockDocumentCreation(Base):
    __tablename__='stock_document_creation'
    __table_args__=(UniqueConstraint('request_key'),UniqueConstraint('kind','document_id'))
    id=Column(Integer,primary_key=True)
    kind=Column(String(20),nullable=False,index=True)
    document_id=Column(Integer,nullable=False,index=True)
    request_key=Column(String(36),nullable=False)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)
