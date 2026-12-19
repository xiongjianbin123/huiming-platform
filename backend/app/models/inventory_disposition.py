from sqlalchemy import Column,Integer,String,Text,UniqueConstraint
from app.database import Base

class InventoryDisposition(Base):
    __tablename__='inventory_disposition'
    __table_args__=(UniqueConstraint('request_key'),UniqueConstraint('document_number'))
    id=Column(Integer,primary_key=True)
    inventory_id=Column(Integer,nullable=False,index=True)
    creator_id=Column(Integer,nullable=False,index=True)
    document_number=Column(String(100),nullable=False)
    request_key=Column(String(36),nullable=False)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)

class InventoryDispositionEvent(Base):
    __tablename__='inventory_disposition_event'
    id=Column(Integer,primary_key=True)
    correction_id=Column(Integer,nullable=False,index=True)
    request_key=Column(String(36),nullable=False,unique=True)
    action=Column(String(20),nullable=False)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)
