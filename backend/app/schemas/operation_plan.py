from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class OperationPlanBase(BaseModel):
    工序计划号: Optional[str] = None
    生产订单号: Optional[str] = None
    工序号: Optional[str] = None
    工序名称: Optional[str] = None
    工序描述: Optional[str] = None
    计划人员: Optional[str] = None
    计划工时: Optional[Decimal] = None
    计划开始日期: Optional[date] = None
    计划完成日期: Optional[date] = None
    工位编码: Optional[str] = None
    工位名称: Optional[str] = None
    设备编码: Optional[str] = None
    设备名称: Optional[str] = None
    工序成本: Optional[Decimal] = None
    工序状态: Optional[str] = "待执行"
    优先级: Optional[int] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None


class OperationPlanCreate(OperationPlanBase):
    pass


class OperationPlanUpdate(OperationPlanBase):
    pass


class OperationPlanOut(OperationPlanBase):
    id: int

    model_config = {"from_attributes": True}
