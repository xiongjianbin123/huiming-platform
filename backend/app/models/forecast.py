from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class Forecast(Base):
    __tablename__ = "forecast"

    id = Column(Integer, primary_key=True, index=True)
    单据编号 = Column(String(50), index=True)
    单据类型 = Column(String(50))
    日期 = Column(Date)
    单据状态 = Column(String(20), default="草稿")
    客户名称 = Column(String(200))
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    规格型号 = Column(String(200))
    单位 = Column(String(20))
    数量 = Column(Numeric(18, 4))
    预测开始日期 = Column(Date)
    预测结束日期 = Column(Date)
    计划跟踪号 = Column(String(50))
    执行数量 = Column(Numeric(18, 4))
    关联数量 = Column(Numeric(18, 4))
    关联生产委外数量 = Column(Numeric(18, 4))
    备注 = Column(Text)
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    审核人 = Column(String(50))
    审核日期 = Column(Date)
    预留类型 = Column(String(50))
    需求优先级 = Column(Integer)
