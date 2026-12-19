from sqlalchemy import Column,Integer,String,Text,UniqueConstraint
from app.database_wms import WmsBase
class BridgeRequest(WmsBase):
 __tablename__='wms_bridge_request'
 id=Column(Integer,primary_key=True)
 request_key=Column(String(36),unique=True,nullable=False)
 payload=Column(Text,nullable=False)
 fingerprint=Column(String(64),nullable=False)
class BridgePosition(WmsBase):
 __tablename__='wms_bridge_position'
 id=Column(Integer,primary_key=True)
 mapping_id=Column(Integer,nullable=False,index=True)
 erp_id=Column(Integer,unique=True,nullable=False)
 wms_id=Column(Integer,nullable=False,index=True)
 on_hand=Column(Integer,nullable=False)
 available=Column(Integer,nullable=False)
 frozen=Column(Integer,nullable=False)
class BridgeEvent(WmsBase):
 __tablename__='wms_bridge_event'
 id=Column(Integer,primary_key=True)
 mapping_id=Column(Integer,nullable=False,index=True)
 request_key=Column(String(36),unique=True,nullable=True)
 source_key=Column(String(160),unique=True,nullable=False)
 payload=Column(Text,nullable=False)
 fingerprint=Column(String(64),nullable=False)
