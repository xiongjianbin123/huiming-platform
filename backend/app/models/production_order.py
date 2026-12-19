from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class ProductionOrder(Base):
    __tablename__ = "production_order"

    id = Column(Integer, primary_key=True, index=True)
    生产订单号 = Column(String(50), index=True)
    产品编码 = Column(String(50), index=True)
    产品名称 = Column(String(200))
    规格型号 = Column(String(200))
    订单数量 = Column(Numeric(18, 4))
    计划开始日期 = Column(Date)
    计划完成日期 = Column(Date)
    实际开始日期 = Column(Date)
    实际完成日期 = Column(Date)
    生产状态 = Column(String(20), default="待生产")
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    备注 = Column(Text)
