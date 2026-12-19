from pydantic import BaseModel, Field
from typing import Optional
from datetime import date
from decimal import Decimal
from uuid import UUID


class MaterialRequisitionBase(BaseModel):
    领料单号: Optional[str] = None
    生产订单号: Optional[str] = None
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    规格型号: Optional[str] = None
    领料数量: Optional[Decimal] = None
    实领数量: Optional[Decimal] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    仓库: Optional[str] = None
    备注: Optional[str] = None
    单据状态: Optional[str] = "草稿"


class MaterialRequisitionCreate(MaterialRequisitionBase):
    领料数量: Optional[Decimal] = Field(None, ge=0, max_digits=18, decimal_places=4, allow_inf_nan=False)
    实领数量: Optional[Decimal] = Field(None, ge=0, max_digits=18, decimal_places=4, allow_inf_nan=False)


class MaterialRequisitionUpdate(MaterialRequisitionBase):
    expected_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    领料数量: Optional[Decimal] = Field(None, ge=0, max_digits=18, decimal_places=4, allow_inf_nan=False)
    实领数量: Optional[Decimal] = Field(None, ge=0, max_digits=18, decimal_places=4, allow_inf_nan=False)


class MaterialRequisitionOut(MaterialRequisitionBase):
    id: int

    model_config = {"from_attributes": True}


class MaterialAllocation(BaseModel):
    inventory_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4, allow_inf_nan=False)


class MaterialIssueRequest(BaseModel):
    request_key: UUID
    expected_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    allocations: list[MaterialAllocation] = Field(min_length=1, max_length=100)
    unit_confirmed: bool = Field(False, strict=True)


class MaterialChangeRequest(BaseModel):
    expected_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')


class MaterialReturnRequest(BaseModel):
    request_key: UUID
    expected_fingerprint: str = Field(pattern=r'^[0-9a-f]{64}$')
    document_number: str = Field(min_length=1, max_length=80)
    evidence: str = Field(min_length=4, max_length=2000)
    allocations: list[MaterialAllocation] = Field(min_length=1, max_length=100)
    frozen_confirmed: bool = Field(False, strict=True)
