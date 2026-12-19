"""Equipment spare planning; formal compatibility and actual issue require evidence."""
from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import Field, StrictInt
from app.routers.manufacturing import Body

class SpareMapping(Body):
    request_id: UUID
    equipment_id: str
    product_id: StrictInt = Field(gt=0, le=2**63-1)
    warehouse_id: StrictInt = Field(gt=0, le=2**63-1)
    warning_stock: StrictInt = Field(ge=0, le=10**12)
    reference: str = Field(min_length=4, max_length=300)
    evidence: str = Field(min_length=4, max_length=4000)
    source_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')

class SparePlan(Body):
    request_id: UUID
    mapping_id: StrictInt = Field(gt=0, le=2**63-1)
    task_id: StrictInt = Field(gt=0, le=2**63-1)
    quantity: StrictInt = Field(gt=0, le=10**12)
    needed_on: date
    reference: str = Field(min_length=4, max_length=300)
    evidence: str = Field(min_length=4, max_length=4000)

class SpareAction(Body):
    request_id: UUID
    revision: StrictInt = Field(ge=0)
    content_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    action: Literal['approve','retire','link','verify','cancel','void']
    reference: str = Field(min_length=4, max_length=300)
    evidence: str = Field(min_length=4, max_length=4000)
    outbound_item_id: StrictInt | None = Field(default=None, gt=0, le=2**63-1)
    source_sha256: str = Field(default='', pattern=r'^([a-f0-9]{64})?$')
