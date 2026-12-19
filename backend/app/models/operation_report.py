from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class OperationReport(Base):
    __tablename__ = "operation_report"

    id = Column(Integer, primary_key=True, index=True)
    汇报单号 = Column(String(50), index=True)
    工序计划号 = Column(String(50), index=True)
    生产订单号 = Column(String(50), index=True)
    工序号 = Column(String(50))
    工序名称 = Column(String(100))
    汇报人员 = Column(String(50))
    实际工时 = Column(Numeric(10, 2))
    实际开始日期 = Column(Date)
    实际完成日期 = Column(Date)
    合格数量 = Column(Numeric(18, 4))
    不合格数量 = Column(Numeric(18, 4))
    工序成本 = Column(Numeric(18, 2))
    工序状态 = Column(String(20))
    工位编码 = Column(String(50))
    工位名称 = Column(String(100))
    完成进度 = Column(Numeric(5, 2))
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
