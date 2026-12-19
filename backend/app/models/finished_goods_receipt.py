from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class FinishedGoodsReceipt(Base):
    __tablename__ = "finished_goods_receipt"

    id = Column(Integer, primary_key=True, index=True)
    成品入库单号 = Column(String(50), index=True)
    生产订单号 = Column(String(50), index=True)
    产品编码 = Column(String(50), index=True)
    产品名称 = Column(String(200))
    规格型号 = Column(String(200))
    入库数量 = Column(Numeric(18, 4))
    合格数量 = Column(Numeric(18, 4))
    不合格数量 = Column(Numeric(18, 4))
    仓库编码 = Column(String(50))
    仓库名称 = Column(String(100))
    库位 = Column(String(100))
    单据状态 = Column(String(20), default="草稿")
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
    备注 = Column(Text)
