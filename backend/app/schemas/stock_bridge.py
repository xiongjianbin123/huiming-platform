from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field
class BridgeCreate(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 request_key:UUID
 expected_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
 kind:Literal['mapping','reconcile']
 erp_ids:list[int]=Field(min_length=1,max_length=100)
 wms_id:int=Field(gt=0)
 mapping_id:int|None=None
 evidence:str=Field(min_length=8,max_length=4000)
 confirmed:bool=Field(strict=True)
class BridgeAction(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 request_key:UUID
 expected_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')
 action:Literal['approve','reject']
 evidence:str=Field(min_length=8,max_length=4000)
