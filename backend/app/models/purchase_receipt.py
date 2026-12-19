from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class PurchaseReceipt(Base):
    __tablename__ = "purchase_receipt"

    id = Column(Integer, primary_key=True, index=True)
    采购入库单号 = Column(String(50), index=True)
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    规格型号 = Column(String(200))
    收货数量 = Column(Numeric(18, 4))
    合格数量 = Column(Numeric(18, 4))
    不合格数量 = Column(Numeric(18, 4))
    采购单号 = Column(String(50), index=True)
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改日期 = Column(Date)
    单据状态 = Column(String(20), default="草稿")
