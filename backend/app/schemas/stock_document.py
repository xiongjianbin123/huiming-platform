from pydantic import BaseModel,Field
from uuid import UUID
from app.schemas.material_requisition import MaterialAllocation


class StockDocumentChange(BaseModel):
    expected_fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')


class StockDocumentConfirm(StockDocumentChange):
    request_key:UUID
    allocations:list[MaterialAllocation]=Field(min_length=1,max_length=100)
    unit_confirmed:bool=Field(False,strict=True)
    evidence:str=Field(min_length=4,max_length=2000)
