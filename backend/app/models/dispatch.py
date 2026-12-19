from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class Dispatch(Base):
    __tablename__ = "dispatch"

    id = Column(Integer, primary_key=True, index=True)
    出库单号 = Column(String(50), index=True)
    客户名称 = Column(String(200))
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    规格型号 = Column(String(200))
    出库数量 = Column(Numeric(18, 4))
    仓库编码 = Column(String(50))
    仓库名称 = Column(String(100))
    库位 = Column(String(100))
    关联预测单号 = Column(String(50))
    单据状态 = Column(String(20), default="草稿")
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
    备注 = Column(Text)
