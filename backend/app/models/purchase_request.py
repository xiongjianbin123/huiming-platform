from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class PurchaseRequest(Base):
    __tablename__ = "purchase_request"

    id = Column(Integer, primary_key=True, index=True)
    采购申请单号 = Column(String(50), index=True)
    采购员 = Column(String(50))
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    申请数量 = Column(Numeric(18, 4))
    采购员备注 = Column(Text)
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
    单据状态 = Column(String(20), default="草稿")
