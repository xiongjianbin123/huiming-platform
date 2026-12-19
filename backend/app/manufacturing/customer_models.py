"""Customer realm contracts; secrets are never part of frozen business payloads."""
from datetime import datetime,timezone
from typing import Literal
from uuid import UUID
from pydantic import Field,SecretStr,StrictInt,field_validator
from app.routers.manufacturing import Body

def instant(value):
    when=datetime.fromisoformat(value)
    if when.tzinfo is None or when.utcoffset() is None:raise ValueError('时间必须包含时区')
    return when.astimezone(timezone.utc)

class IdentityFields(Body):
    request_id:UUID
    username:str=Field(min_length=3,max_length=64,pattern=r'^[a-z0-9][a-z0-9_.-]*$')
    display_name:str=Field(min_length=2,max_length=100)
    company:str=Field(min_length=2,max_length=120)
    valid_until:str
    authorization_reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=4000)
    @field_validator('valid_until')
    @classmethod
    def deadline(cls,v):return instant(v).isoformat()

class IdentityCreate(IdentityFields):
    initial_password:SecretStr=Field(min_length=15,max_length=128)
    @field_validator('initial_password',mode='before')
    @classmethod
    def preserve_secret(cls,v):return SecretStr(v) if isinstance(v,str) else v

class PublicationCreate(Body):
    request_id:UUID
    customer_id:StrictInt=Field(gt=0,le=2**63-1)
    package_id:StrictInt=Field(gt=0,le=2**63-1)
    shipment_tracking:bool=Field(default=False,strict=True)
    valid_until:str
    authorization_reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=4000)
    @field_validator('valid_until')
    @classmethod
    def deadline(cls,v):return instant(v).isoformat()

class AccessAction(Body):
    request_id:UUID
    revision:int=Field(strict=True,ge=0)
    action:Literal['activate','suspend','publish','revoke']
    content_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
    authorization_reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=4000)

class Login(Body):
    username:str=Field(min_length=3,max_length=64,pattern=r'^[a-z0-9][a-z0-9_.-]*$')
    password:SecretStr=Field(min_length=1,max_length=128)
    @field_validator('password',mode='before')
    @classmethod
    def preserve_secret(cls,v):return SecretStr(v) if isinstance(v,str) else v

class PasswordChange(Body):
    old_password:SecretStr=Field(min_length=1,max_length=128)
    new_password:SecretStr=Field(min_length=15,max_length=128)
    @field_validator('old_password','new_password',mode='before')
    @classmethod
    def preserve_secret(cls,v):return SecretStr(v) if isinstance(v,str) else v
