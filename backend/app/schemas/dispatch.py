from pydantic import BaseModel,Field
from typing import Optional
from datetime import date
from decimal import Decimal
from uuid import UUID


class DispatchBase(BaseModel):
    出库单号: Optional[str] = None
    客户名称: Optional[str] = None
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    规格型号: Optional[str] = None
    出库数量: Optional[Decimal] = None
    仓库编码: Optional[str] = None
    仓库名称: Optional[str] = None
    库位: Optional[str] = None
    关联预测单号: Optional[str] = None
    单据状态: Optional[str] = "草稿"
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None
    备注: Optional[str] = None


class DispatchCreate(DispatchBase):
    request_key: UUID


class DispatchUpdate(DispatchBase):
    expected_fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')


class DispatchOut(DispatchBase):
    id: int

    model_config = {"from_attributes": True}
