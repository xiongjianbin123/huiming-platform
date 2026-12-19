from sqlalchemy import Column, Integer, String
from app.database import Base


class FinishedMaterial(Base):
    __tablename__ = "finished_material"

    id = Column(Integer, primary_key=True, index=True)
    编码 = Column(String(50), index=True)
    名称 = Column(String(200))
    描述 = Column(String(500))
    类别编码 = Column(String(20))
    类别名称 = Column(String(100))
