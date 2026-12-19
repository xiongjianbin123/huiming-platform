from pydantic import BaseModel
from typing import Optional, List
from datetime import date
from decimal import Decimal


class ProductionOrderBase(BaseModel):
    生产订单号: Optional[str] = None
    产品编码: Optional[str] = None
    产品名称: Optional[str] = None
    规格型号: Optional[str] = None
    订单数量: Optional[Decimal] = None
    计划开始日期: Optional[date] = None
    计划完成日期: Optional[date] = None
    实际开始日期: Optional[date] = None
    实际完成日期: Optional[date] = None
    生产状态: Optional[str] = "待生产"
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    备注: Optional[str] = None


class ProductionOrderCreate(ProductionOrderBase):
    pass


class ProductionOrderUpdate(ProductionOrderBase):
    pass


class ProductionOrderOut(ProductionOrderBase):
    id: int

    model_config = {"from_attributes": True}


class BomCheckItem(BaseModel):
    物料编码: str
    物料名称: str
    规格型号: Optional[str] = None
    单位: Optional[str] = None
    需求数量: Optional[Decimal] = None
    可用库存: Optional[Decimal] = None
    是否满足: Optional[bool] = None
