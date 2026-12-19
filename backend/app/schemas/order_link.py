from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field
Kind=Literal['forecast','purchase_request','purchase_receipt','dispatch','customer_receipt']
class LinkCreate(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    request_key:UUID
    expected_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
    kind:Kind
    source_id:int=Field(gt=0)
    parent_id:int|None=Field(default=None,gt=0)
    quantity:Decimal=Field(gt=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    unit:str=Field(min_length=1,max_length=30)
    reference:str=Field(min_length=2,max_length=160)
    evidence:str=Field(min_length=4,max_length=4000)
    counterparty:str=Field(default='',max_length=160)
    unit_confirmed:bool=Field(False,strict=True)
class LinkAction(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    request_key:UUID
    expected_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
    action:Literal['approve','reject','void','revoke']
    evidence:str=Field(min_length=4,max_length=4000)
