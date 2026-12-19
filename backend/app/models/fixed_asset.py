from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class FixedAsset(Base):
    __tablename__ = "fixed_asset"

    id = Column(Integer, primary_key=True, index=True)
    资产编码 = Column(String(50), index=True)
    资产名称 = Column(String(200))
    资产分类 = Column(String(50))
    规格型号 = Column(String(200))
    存放地点 = Column(String(100))
    使用部门 = Column(String(100))
    使用人 = Column(String(50))
    供应商 = Column(String(200))
    购置日期 = Column(Date)
    购置金额 = Column(Numeric(18, 2))
    使用年限 = Column(Integer)
    残值率 = Column(Numeric(5, 2))
    累计折旧 = Column(Numeric(18, 2))
    净值 = Column(Numeric(18, 2))
    资产状态 = Column(String(20), default="在用")
    备注 = Column(Text)
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
