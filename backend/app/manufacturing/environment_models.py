from datetime import datetime,timezone,date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import Field,StrictInt,field_validator,model_validator
from app.routers.manufacturing import Body

Metric=Literal['temperature','humidity','wrist_resistance','surface_resistance','floor_resistance','ground_resistance']
def decimal_text(v):
 try:n=Decimal(v)
 except ArithmeticError:raise ValueError('请填写十进制原值') from None
 if not n.is_finite() or abs(n)>Decimal('1000000000000000000') or n.as_tuple().exponent < -6:raise ValueError('原值需为最多6位小数的有限十进制数')
 s=format(n,'f');return '0' if n==0 else s.rstrip('0').rstrip('.') if '.' in s else s
def physical(metric,v):
 n=Decimal(v)
 if metric=='temperature' and n<Decimal('-273.15') or metric=='humidity' and not 0<=n<=100 or metric not in ('temperature','humidity') and n<0:raise ValueError('原值超出指标物理范围')
 return v

class EnvironmentPoint(Body):
 request_id:UUID
 code:str=Field(min_length=2,max_length=64,pattern=r'^[\w.\-]+$')
 title:str=Field(min_length=2,max_length=120)
 metric:Metric
 zone_id:str
 equipment_id:str=Field(default='',max_length=64)
 process_id:str=Field(default='',max_length=64)
 physical_serial:str=Field(min_length=2,max_length=120)
 lower:str|None=Field(default=None,max_length=30)
 upper:str|None=Field(default=None,max_length=30)
 criterion_reference:str=Field(default='',max_length=300)
 criterion_version:str=Field(default='',max_length=120)
 valid_from:date|None=None
 valid_until:date|None=None
 calibration_reference:str=Field(default='',max_length=300)
 calibration_until:date|None=None
 max_age_minutes:StrictInt=Field(ge=1,le=10080)
 document_id:str=Field(default='',max_length=80)
 document_sha256:str=Field(default='',pattern=r'^([a-f0-9]{64})?$')
 evidence:str=Field(min_length=4,max_length=4000)
 @field_validator('lower','upper')
 @classmethod
 def numbers(cls,v):return decimal_text(v) if v is not None else None
 @model_validator(mode='after')
 def relations(self):
  for v in (self.lower,self.upper):
   if v is not None:physical(self.metric,v)
  if self.lower is not None and self.upper is not None and Decimal(self.lower)>Decimal(self.upper):raise ValueError('下限不能高于上限')
  if self.valid_from and self.valid_until and self.valid_from>self.valid_until:raise ValueError('适用日期次序错误')
  if bool(self.document_id)!=bool(self.document_sha256):raise ValueError('工程原件编号和指纹需同时提供')
  return self

class EnvironmentObservation(Body):
 request_id:UUID
 point_id:StrictInt=Field(gt=0,le=2**63-1)
 point_revision:StrictInt=Field(ge=0)
 point_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
 value:str=Field(max_length=30)
 observed_at:datetime
 origin:Literal['manual','import','simulation']
 quality:Literal['reported','good','bad','unknown']
 external_reference:str=Field(default='',max_length=300)
 reference:str=Field(min_length=4,max_length=300)
 evidence:str=Field(min_length=4,max_length=4000)
 @field_validator('value')
 @classmethod
 def number(cls,v):return decimal_text(v)
 @field_validator('observed_at')
 @classmethod
 def occurred(cls,v):
  if v.tzinfo is None or v.utcoffset() is None or v>datetime.now(timezone.utc):raise ValueError('实际发生时间需含时区且不晚于现在')
  return v.astimezone(timezone.utc)
 @model_validator(mode='after')
 def source(self):
  if self.origin=='import':
   if len(self.external_reference)<4:raise ValueError('资料导入需原记录或报文编号')
  elif self.external_reference or self.quality!='reported':raise ValueError('人工或演示不声明接口原质量和报文编号')
  return self

class EnvironmentAction(Body):
 request_id:UUID
 revision:StrictInt=Field(ge=0)
 content_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
 action:Literal['approve','retire','review','void']
 reference:str=Field(min_length=4,max_length=300)
 evidence:str=Field(min_length=4,max_length=4000)
