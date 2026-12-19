from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, StrictInt, model_validator
from app.routers.manufacturing import Body

Id = Annotated[StrictInt, Field(gt=0, le=2**63-1)]
Serial = Annotated[str, Field(min_length=2, max_length=100, pattern=r'^[\w.\-]+$')]
Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]


class PackedItem(Body):
    serial: Serial
    origin_box_id: Id | None = None
    origin_serial: Serial | None = None
    authorization_id: Id | None = None


class PackingPlan(Body):
    order_id: Id
    dispatch_id: Id
    dispatch_link_id: Id | None = None
    package_id: Id
    box_number: str = Field(min_length=2, max_length=120)
    mode: Literal['initial', 'replacement'] = 'initial'
    items: list[PackedItem] = Field(min_length=1, max_length=100)
    unit_confirmed: bool = Field(False, strict=True)
    reference: str = Field(min_length=4, max_length=160)
    evidence: str = Field(min_length=4, max_length=4000)

    @model_validator(mode='after')
    def exact_items(self):
        if len({i.serial for i in self.items}) != len(self.items):
            raise ValueError('同一序列号不能在箱内重复')
        if self.mode == 'initial':
            if self.dispatch_link_id is None or any(i.origin_box_id or i.origin_serial or i.authorization_id for i in self.items):
                raise ValueError('首次交付需明确原发货关联，不能填写补发指针')
        elif self.dispatch_link_id is not None or any(not i.origin_box_id or not i.origin_serial or not i.authorization_id for i in self.items):
            raise ValueError('补发需逐件明确原箱、原序列号与独立补发授权；使用新的出库原行')
        origins = [(i.origin_box_id, i.origin_serial) for i in self.items if i.origin_box_id]
        if len(set(origins)) != len(origins):
            raise ValueError('同一原交付单件不能在一箱内补发两次')
        return self


class PackingCreate(PackingPlan):
    request_key: UUID
    expected_fingerprint: Digest


class ShipmentAction(Body):
    request_key: UUID
    expected_fingerprint: Digest
    action: Literal['seal', 'unseal', 'void', 'ship', 'receive', 'report_exception',
                    'approve_replacement', 'reject_replacement', 'revoke_replacement']
    serials: list[Serial] = Field(default_factory=list, max_length=100)
    incident_id: Id | None = None
    reason_type: Literal['', 'lost', 'damaged', 'returned', 'wrong_delivery'] = ''
    carrier: str = Field(default='', max_length=120)
    tracking_number: str = Field(default='', max_length=160)
    received_by: str = Field(default='', max_length=120)
    reference: str = Field(min_length=4, max_length=160)
    evidence: str = Field(min_length=4, max_length=4000)

    @model_validator(mode='after')
    def action_fields(self):
        if len(set(self.serials)) != len(self.serials):
            raise ValueError('操作序列号不能重复')
        if self.action == 'ship':
            if len(self.carrier) < 2 or len(self.tracking_number) < 4:
                raise ValueError('交接需承运方与实际运单编号')
        elif self.carrier or self.tracking_number:
            raise ValueError('本操作不填写承运信息')
        if self.action == 'receive':
            if not self.serials or len(self.received_by) < 2:
                raise ValueError('需选择实际签收的序列号并登记实际签收人')
        elif self.received_by:
            raise ValueError('本操作不填写签收人')
        if self.action == 'report_exception':
            if len(self.serials) != 1 or not self.reason_type:
                raise ValueError('异常需明确一件原产品及原因')
        elif self.reason_type:
            raise ValueError('本操作不填写异常类型')
        if self.action in ('approve_replacement', 'reject_replacement', 'revoke_replacement'):
            if not self.incident_id or self.serials:
                raise ValueError('核对补发需明确原异常记录，不另填序列号')
        elif self.incident_id:
            raise ValueError('本操作不引用异常记录')
        if self.action not in ('receive', 'report_exception') and self.serials:
            raise ValueError('本操作不填写部分序列号')
        return self
