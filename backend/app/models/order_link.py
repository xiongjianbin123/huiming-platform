from sqlalchemy import Column,Integer,String,Text
from app.database import Base

class OrderLink(Base):
    __tablename__='order_link'
    id=Column(Integer,primary_key=True)
    order_id=Column(Integer,nullable=False,index=True)
    kind=Column(String(30),nullable=False,index=True)
    source_id=Column(Integer,nullable=False,index=True)
    creator_id=Column(Integer,nullable=False,index=True)
    request_key=Column(String(36),nullable=False,unique=True)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)

class OrderLinkEvent(Base):
    __tablename__='order_link_event'
    id=Column(Integer,primary_key=True)
    link_id=Column(Integer,nullable=False,index=True)
    request_key=Column(String(36),nullable=False,unique=True)
    payload=Column(Text,nullable=False)
    fingerprint=Column(String(64),nullable=False)
