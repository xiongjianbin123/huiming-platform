from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class OperationReportBase(BaseModel):
    汇报单号: Optional[str] = None
    工序计划号: Optional[str] = None
    生产订单号: Optional[str] = None
    工序号: Optional[str] = None
    工序名称: Optional[str] = None
    汇报人员: Optional[str] = None
    实际工时: Optional[Decimal] = None
    实际开始日期: Optional[date] = None
    实际完成日期: Optional[date] = None
    合格数量: Optional[Decimal] = None
    不合格数量: Optional[Decimal] = None
    工序成本: Optional[Decimal] = None
    工序状态: Optional[str] = None
    工位编码: Optional[str] = None
    工位名称: Optional[str] = None
    完成进度: Optional[Decimal] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None


class OperationReportCreate(OperationReportBase):
    pass


class OperationReportUpdate(OperationReportBase):
    pass


class OperationReportOut(OperationReportBase):
    id: int

    model_config = {"from_attributes": True}
