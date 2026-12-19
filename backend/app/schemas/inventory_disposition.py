from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field

class DispositionChange(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    request_key:UUID
    expected_fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')

class DispositionCreate(DispositionChange):
    document_number:str=Field(min_length=2,max_length=100)
    operation:Literal['freeze','release','scrap','supplier_return','rework_send','rework_receive']
    counterparty:str=Field(default='',max_length=160)
    logistics_reference:str=Field(default='',max_length=160)
    hold_id:int=Field(gt=0)
    origin_id:int|None=Field(default=None,gt=0)
    quantity:Decimal=Field(gt=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    frozen:Decimal=Field(ge=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    on_hand:Decimal=Field(ge=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    available:Decimal=Field(ge=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    reason:str=Field(min_length=4,max_length=2000)
    evidence:str=Field(min_length=4,max_length=4000)
    unit_confirmed:bool=Field(False,strict=True)

class DispositionAction(DispositionChange):
    received_quantity:Decimal|None=Field(default=None,gt=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    received_by:str=Field(default='',max_length=160)
    receipt_reference:str=Field(default='',max_length=160)
    action:Literal['approve','withdraw','reject','void','apply','acknowledge']
    evidence:str=Field(min_length=4,max_length=4000)
    unit_confirmed:bool=Field(False,strict=True)
