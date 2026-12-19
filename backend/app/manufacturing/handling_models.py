from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import Field, StrictInt, field_validator, model_validator
from app.routers.manufacturing import Body
from app.manufacturing.environment_models import decimal_text, physical


class PackageBody(Body):
    request_id: UUID
    code: str = Field(min_length=2, max_length=80, pattern=r'^[A-Za-z0-9_.-]+$')
    lot_id: StrictInt = Field(gt=0, le=2**63-1)
    lot_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    kind: Literal['msd', 'solder_paste']
    label: str = Field(min_length=2, max_length=300)
    msl_label: str = Field(default='', max_length=80)
    quantity: str | None = Field(default=None, max_length=30)
    reference: str = Field(min_length=4, max_length=300)
    evidence: str = Field(min_length=4, max_length=4000)

    @field_validator('code')
    @classmethod
    def canonical(cls, value): return value.upper()

    @field_validator('quantity')
    @classmethod
    def number(cls, value):
        if value is None: return None
        value = decimal_text(value)
        if Decimal(value) <= 0: raise ValueError('包装数量需大于零')
        return value

    @model_validator(mode='after')
    def applies(self):
        if self.kind == 'solder_paste' and self.msl_label: raise ValueError('锡膏包装不填写元器件MSL等级')
        return self


class HandlingBody(Body):
    request_id: UUID
    package_revision: StrictInt = Field(ge=0)
    package_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    operation: Literal['storage', 'thaw', 'mix', 'open', 'dry', 'reseal', 'use', 'discard']
    started_at: datetime
    ended_at: datetime | None = None
    origin: Literal['manual', 'import', 'simulation']
    external_reference: str = Field(default='', max_length=300)
    equipment_id: str = Field(default='', max_length=80)
    process_id: str = Field(default='', max_length=80)
    location: str = Field(min_length=2, max_length=200)
    temperature_c: str | None = Field(default=None, max_length=30)
    humidity_rh: str | None = Field(default=None, max_length=30)
    reference: str = Field(min_length=4, max_length=300)
    criterion_reference: str = Field(default='', max_length=300)
    evidence: str = Field(min_length=4, max_length=4000)

    @field_validator('started_at', 'ended_at')
    @classmethod
    def instant(cls, value):
        if value is None: return None
        if value.tzinfo is None or value.utcoffset() is None or value > datetime.now(timezone.utc):
            raise ValueError('实际发生时间需含时区且不能晚于现在')
        return value.astimezone(timezone.utc)

    @field_validator('temperature_c', 'humidity_rh')
    @classmethod
    def number(cls, value, info):
        if value is None: return None
        return physical('temperature' if info.field_name == 'temperature_c' else 'humidity', decimal_text(value))

    @model_validator(mode='after')
    def ordered(self):
        if self.ended_at and self.ended_at < self.started_at: raise ValueError('结束不能早于开始')
        if self.origin == 'import' and len(self.external_reference) < 4: raise ValueError('导入需原系统记录编号')
        if self.origin != 'import' and self.external_reference: raise ValueError('人工或演示不声明原系统报文编号')
        return self


class HandlingAction(Body):
    request_id: UUID
    package_revision: StrictInt = Field(ge=0)
    revision: StrictInt = Field(ge=0)
    content_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    action: Literal['review', 'void']
    reference: str = Field(min_length=4, max_length=300)
    evidence: str = Field(min_length=4, max_length=4000)
