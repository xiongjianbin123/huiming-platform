from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class PurchaseRequestBase(BaseModel):
    采购申请单号: Optional[str] = None
    采购员: Optional[str] = None
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    申请数量: Optional[Decimal] = None
    采购员备注: Optional[str] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None
    单据状态: Optional[str] = "草稿"


class PurchaseRequestCreate(PurchaseRequestBase):
    pass


class PurchaseRequestUpdate(PurchaseRequestBase):
    pass


class PurchaseRequestOut(PurchaseRequestBase):
    id: int

    model_config = {"from_attributes": True}
