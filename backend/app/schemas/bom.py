from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class BOMBase(BaseModel):
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    规格型号: Optional[str] = None
    单位: Optional[str] = None
    生产产品编码: Optional[str] = None
    生产产品名称: Optional[str] = None
    生产产品规格型号: Optional[str] = None
    用量: Optional[Decimal] = None
    损耗率: Optional[Decimal] = None
    开始日期: Optional[date] = None
    结束日期: Optional[date] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None


class BOMCreate(BOMBase):
    pass


class BOMUpdate(BOMBase):
    pass


class BOMOut(BOMBase):
    id: int

    model_config = {"from_attributes": True}
