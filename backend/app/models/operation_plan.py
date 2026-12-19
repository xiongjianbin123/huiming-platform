from sqlalchemy import Column, Integer, String, Date, Numeric, Text
from app.database import Base


class OperationPlan(Base):
    __tablename__ = "operation_plan"

    id = Column(Integer, primary_key=True, index=True)
    工序计划号 = Column(String(50), index=True)
    生产订单号 = Column(String(50), index=True)
    工序号 = Column(String(50))
    工序名称 = Column(String(100))
    工序描述 = Column(Text)
    计划人员 = Column(String(50))
    计划工时 = Column(Numeric(10, 2))
    计划开始日期 = Column(Date)
    计划完成日期 = Column(Date)
    工位编码 = Column(String(50))
    工位名称 = Column(String(100))
    设备编码 = Column(String(50))
    设备名称 = Column(String(100))
    工序成本 = Column(Numeric(18, 2))
    工序状态 = Column(String(20), default="待执行")
    优先级 = Column(Integer)
    创建人 = Column(String(50))
    创建日期 = Column(Date)
    修改人 = Column(String(50))
    修改日期 = Column(Date)
