from pydantic import BaseModel
from typing import Optional
from datetime import date
from decimal import Decimal


class ForecastBase(BaseModel):
    单据编号: Optional[str] = None
    单据类型: Optional[str] = None
    日期: Optional[date] = None
    单据状态: Optional[str] = "草稿"
    客户名称: Optional[str] = None
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    规格型号: Optional[str] = None
    单位: Optional[str] = None
    数量: Optional[Decimal] = None
    预测开始日期: Optional[date] = None
    预测结束日期: Optional[date] = None
    计划跟踪号: Optional[str] = None
    执行数量: Optional[Decimal] = None
    关联数量: Optional[Decimal] = None
    关联生产委外数量: Optional[Decimal] = None
    备注: Optional[str] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    审核人: Optional[str] = None
    审核日期: Optional[date] = None
    预留类型: Optional[str] = None
    需求优先级: Optional[int] = None


class ForecastCreate(ForecastBase):
    pass


class ForecastUpdate(ForecastBase):
    pass


class ForecastOut(ForecastBase):
    id: int

    model_config = {"from_attributes": True}
