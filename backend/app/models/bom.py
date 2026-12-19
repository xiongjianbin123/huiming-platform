from sqlalchemy import Column, Integer, String, Date, Numeric
from app.database import Base


class BOM(Base):
    __tablename__ = "bom"

    id = Column(Integer, primary_key=True, index=True)
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    规格型号 = Column(String(200))
    单位 = Column(String(20))
    生产产品编码 = Column(String(50), index=True)
    生产产品名称 = Column(String(200))
    生产产品规格型号 = Column(String(200))
    用量 = Column(Numeric(18, 6))
    损耗率 = Column(Numeric(8, 4))
    开始日期 = Column(Date)
    结束日期 = Column(Date)
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
