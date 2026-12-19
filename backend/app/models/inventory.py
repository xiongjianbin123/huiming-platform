from sqlalchemy import Column, Integer, String, Date, Numeric
from app.database import Base


class Inventory(Base):
    __tablename__ = "inventory"

    id = Column(Integer, primary_key=True, index=True)
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    规格型号 = Column(String(200))
    单位 = Column(String(20))
    仓库编码 = Column(String(50))
    仓库名称 = Column(String(100))
    库位 = Column(String(100))
    现有数量 = Column(Numeric(18, 4), default=0)
    待入库数量 = Column(Numeric(18, 4), default=0)
    待出库数量 = Column(Numeric(18, 4), default=0)
    可用库存 = Column(Numeric(18, 4), default=0)
    冻结数量 = Column(Numeric(18, 4), default=0)
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
