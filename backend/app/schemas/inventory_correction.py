from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field

class CorrectionChange(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    request_key:UUID
    expected_fingerprint:str=Field(pattern=r'^[0-9a-f]{64}$')

class CorrectionCreate(CorrectionChange):
    document_number:str=Field(min_length=2,max_length=100)
    on_hand:Decimal=Field(ge=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    available:Decimal=Field(ge=0,lt=Decimal('100000000000000'),max_digits=18,decimal_places=4)
    reason:str=Field(min_length=4,max_length=2000)
    evidence:str=Field(min_length=4,max_length=4000)
    unit_confirmed:bool=Field(False,strict=True)

class CorrectionAction(CorrectionChange):
    action:Literal['approve','withdraw','reject','void','apply']
    evidence:str=Field(min_length=4,max_length=4000)
    unit_confirmed:bool=Field(False,strict=True)
