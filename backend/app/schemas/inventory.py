from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class InventoryBase(BaseModel):
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    规格型号: Optional[str] = None
    单位: Optional[str] = None
    仓库编码: Optional[str] = None
    仓库名称: Optional[str] = None
    库位: Optional[str] = None
    现有数量: Optional[Decimal] = None
    待入库数量: Optional[Decimal] = None
    待出库数量: Optional[Decimal] = None
    可用库存: Optional[Decimal] = None
    冻结数量: Optional[Decimal] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None


class InventoryCreate(InventoryBase):
    pass


class InventoryUpdate(InventoryBase):
    pass


class InventoryOut(InventoryBase):
    id: int

    model_config = {"from_attributes": True}
