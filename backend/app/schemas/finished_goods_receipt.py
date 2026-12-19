from pydantic import BaseModel,Field
from typing import Optional
from datetime import date
from decimal import Decimal
from uuid import UUID


class FinishedGoodsReceiptBase(BaseModel):
    成品入库单号: Optional[str] = None
    生产订单号: Optional[str] = None
    产品编码: Optional[str] = None
    产品名称: Optional[str] = None
    规格型号: Optional[str] = None
    入库数量: Optional[Decimal] = None
    合格数量: Optional[Decimal] = None
    不合格数量: Optional[Decimal] = None
    仓库编码: Optional[str] = None
    仓库名称: Optional[str] = None
    库位: Optional[str] = None
    单据状态: Optional[str] = "草稿"
    创建人: Optional[str] = None
    创建日期: Optional[date] = None
    修改人: Optional[str] = None
    修改日期: Optional[date] = None
    备注: Optional[str] = None


class FinishedGoodsReceiptCreate(FinishedGoodsReceiptBase):
    request_key: UUID


class FinishedGoodsReceiptUpdate(FinishedGoodsReceiptBase):
    expected_fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')


class FinishedGoodsReceiptOut(FinishedGoodsReceiptBase):
    id: int

    model_config = {"from_attributes": True}
