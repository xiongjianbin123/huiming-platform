from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class FixedAssetBase(BaseModel):
    资产编码: Optional[str] = None
    资产名称: Optional[str] = None
    资产分类: Optional[str] = None
    规格型号: Optional[str] = None
    存放地点: Optional[str] = None
    使用部门: Optional[str] = None
    使用人: Optional[str] = None
    供应商: Optional[str] = None
    购置日期: Optional[date] = None
    购置金额: Optional[Decimal] = None
    使用年限: Optional[int] = None
    残值率: Optional[Decimal] = None
    累计折旧: Optional[Decimal] = None
    净值: Optional[Decimal] = None
    资产状态: Optional[str] = None
    备注: Optional[str] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None


class FixedAssetCreate(FixedAssetBase):
    pass


class FixedAssetUpdate(FixedAssetBase):
    pass


class FixedAssetOut(FixedAssetBase):
    id: int

    model_config = {"from_attributes": True}
