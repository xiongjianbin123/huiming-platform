from sqlalchemy import Column, Integer, String
from app.database import Base


class RawMaterial(Base):
    __tablename__ = "raw_material"

    id = Column(Integer, primary_key=True, index=True)
    编码 = Column(String(50), index=True)
    名称 = Column(String(200))
    规格型号 = Column(String(200))
    数据状态 = Column(String(20))
    禁用状态 = Column(String(10))
    物料属性 = Column(String(50))
    基本单位 = Column(String(20))
    已使用 = Column(String(10))
