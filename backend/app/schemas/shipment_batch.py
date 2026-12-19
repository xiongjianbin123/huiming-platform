from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.routers.manufacturing import Body
from app.schemas.shipment import Id,Digest,PackingPlan,ShipmentAction,Serial

class ShipmentContentsAction(ShipmentAction):
    action:Literal['check_contents']
    observed_serials:list[Serial]=Field(default_factory=list,max_length=100)
    @model_validator(mode='after')
    def distinct_observed(self):
        if len(set(self.observed_serials))!=len(self.observed_serials):raise ValueError('实物观察序列号不能重复')
        return self

class BatchHandoff(Body):
    box_id:Id
    carrier:str=Field(min_length=2,max_length=120)
    tracking_number:str=Field(min_length=4,max_length=160)

class BatchPlan(Body):
    operation:Literal['pack','repack','seal','unseal','ship']
    box_ids:list[Id]=Field(default_factory=list,max_length=20)
    plans:list[PackingPlan]=Field(default_factory=list,max_length=20)
    handoffs:list[BatchHandoff]=Field(default_factory=list,max_length=20)
    reference:str=Field(min_length=4,max_length=160)
    evidence:str=Field(min_length=4,max_length=4000)
    @model_validator(mode='after')
    def scope(self):
        if len(set(self.box_ids))!=len(self.box_ids):raise ValueError('原箱不能重复选择')
        if self.operation in ('pack','repack'):
            if not self.plans or self.handoffs or (self.operation=='pack' and self.box_ids) or (self.operation=='repack' and not self.box_ids):raise ValueError('请明确新增装箱或拆箱原箱及目标箱')
            if len({p.box_number for p in self.plans})!=len(self.plans):raise ValueError('批次内箱号不能重复')
            serials=[i.serial for p in self.plans for i in p.items]
            if len(serials)>200 or len(set(serials))!=len(serials):raise ValueError('一批最多200件，且不能跨箱重复装箱')
        elif not self.box_ids or self.plans or (self.operation!='ship' and self.handoffs):raise ValueError('批量动作需明确原箱范围')
        if self.operation=='ship' and (len(self.handoffs)!=len(self.box_ids) or {h.box_id for h in self.handoffs}!=set(self.box_ids)):raise ValueError('每箱必须填写一条实际承运交接信息')
        return self

class BatchCreate(BatchPlan):
    request_key:UUID
    expected_fingerprint:Digest

class BoxCollection(Body):
    box_ids:list[Id]=Field(min_length=1,max_length=20)
    purpose:Literal['labels','manifest']='manifest'
    @model_validator(mode='after')
    def distinct(self):
        if len(set(self.box_ids))!=len(self.box_ids):raise ValueError('箱号不能重复选择')
        return self
