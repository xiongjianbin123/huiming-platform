from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class MaterialRequisition(Base):
    __tablename__ = "material_requisition"

    id = Column(Integer, primary_key=True, index=True)
    领料单号 = Column(String(50), index=True)
    生产订单号 = Column(String(50), index=True)
    物料编码 = Column(String(50), index=True)
    物料名称 = Column(String(200))
    规格型号 = Column(String(200))
    领料数量 = Column(Numeric(18, 4))
    实领数量 = Column(Numeric(18, 4))
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    仓库 = Column(String(100))
    备注 = Column(Text)
    单据状态 = Column(String(20), default="草稿")
