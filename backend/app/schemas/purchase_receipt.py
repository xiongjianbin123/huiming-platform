from pydantic import BaseModel,Field
from typing import Optional
from datetime import date
from decimal import Decimal
from uuid import UUID


class PurchaseReceiptBase(BaseModel):
    采购入库单号: Optional[str] = None
    物料编码: Optional[str] = None
    物料名称: Optional[str] = None
    规格型号: Optional[str] = None
    收货数量: Optional[Decimal] = None
    合格数量: Optional[Decimal] = None
    不合格数量: Optional[Decimal] = None
    采购单号: Optional[str] = None
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改日期: Optional[date] = None
    单据状态: Optional[str] = "草稿"


class PurchaseReceiptCreate(PurchaseReceiptBase):
    request_key: UUID


class PurchaseReceiptUpdate(PurchaseReceiptBase):
    expected_fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')


class PurchaseReceiptOut(PurchaseReceiptBase):
    id: int

    model_config = {"from_attributes": True}
