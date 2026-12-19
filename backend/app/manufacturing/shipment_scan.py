"""Read-only exact shipping scans and stable, non-credential box label identities."""
import re
from pydantic import Field, model_validator, field_validator
from typing import Literal
from app.routers.manufacturing import Body
from app.schemas.shipment import Id
from app.manufacturing import shipment_ledger as ledger, shipment_candidates, shipments

BOX_CODE = re.compile(r'HM1\|shipping_box\|([1-9][0-9]{0,18})\|([a-f0-9]{64})\Z')
SERIAL = re.compile(r'[\w.\-]{2,100}\Z')

class ScanRequest(Body):
    code: str = Field(min_length=2, max_length=180)
    purpose: Literal['pack','receive','locate','contents']
    order_id: Id | None = None
    package_id: Id | None = None
    box_id: Id | None = None
    dispatch_id: Id | None = None

    @field_validator('code',mode='before')
    @classmethod
    def raw_code(cls,value):
        if not isinstance(value,str) or len(value)>180 or any(ord(c)<32 or ord(c)==127 for c in value):
            raise ValueError('请逐个扫描原标签，不接受控制字符或批量内容')
        return value

    @model_validator(mode='after')
    def context(self):
        if self.purpose == 'pack' and (not self.order_id or not self.package_id):
            raise ValueError('扫码装箱须先明确订单和交付资料包')
        if self.purpose in ('receive','contents') and not self.box_id:
            raise ValueError('逐件签收须先明确原包装箱')
        return self


def parse(raw, purpose):
    if any(ord(c) < 32 or ord(c) == 127 for c in raw): ledger.fail('条码含控制字符，请逐个扫描原标签',422)
    code = raw.strip(); match = BOX_CODE.fullmatch(code)
    if match:
        ident = int(match[1])
        if ident >= 2**63: ledger.fail('箱标签编号超出有效范围',422)
        return 'box', (ident,match[2])
    if purpose=='locate' and 2<=len(code)<=120 and '|' not in code and not re.match(r'[A-Za-z][A-Za-z0-9+.-]*:',code):
        return 'serial',code
    if code.startswith('HM1|unit|'): code=code[len('HM1|unit|'):]
    if not SERIAL.fullmatch(code): ledger.fail('只接受单件编号或本平台箱标签；网址和批量文本不会被执行',422)
    return 'serial',code


def read(db,wms,mf,user,body):
    shipments.actor(wms,user); book=ledger.book(db); kind,value=parse(body.code,body.purpose)
    if body.purpose=='locate':
        if kind=='box':
            box=book['boxes'].get(value[0])
            if not box or box['fingerprint']!=value[1]: ledger.fail('箱标签与原箱身份不一致，请核对原标签',404)
        else:
            matches=[b for b in book['boxes'].values() if b['fields']['box_number']==value or book['active'].get(value)==b['id']]
            if len(matches)!=1: ledger.fail('未找到唯一原箱，请扫描箱标签或核对完整箱号/已装箱序列号',404 if not matches else 409)
            box=matches[0]
        if body.order_id and box['fields']['order_id']!=body.order_id or body.dispatch_id and box['fields']['dispatch_id']!=body.dispatch_id:
            ledger.fail('扫描对象不属于当前订单或出库行，请返回对应原单查看')
        return {'kind':'box','box':ledger.summary(box),'checked_at':shipments.c.stamp()}
    if kind!='serial': ledger.fail('请扫描每件产品的序列号，箱码不能代替逐件核对',422)
    if body.purpose=='pack':
        if value in book['active']: ledger.fail('该序列号已装入原箱，不能重复装箱')
        rows=shipment_candidates.read(db,wms,mf,user,'serial',order_id=body.order_id,package_id=body.package_id,exact_id=value)
        exact=[r for r in rows['items'] if r['id']==value]
        if len(exact)!=1: ledger.fail('该单件不在当前订单和有效交付资料的可装箱范围，请核对放行与原关联')
        return {'kind':'serial','item':exact[0],'checked_at':shipments.c.stamp()}
    box=book['boxes'].get(body.box_id)
    if not box: ledger.fail('原包装箱不存在',404)
    if body.purpose=='contents':
        if box['phase']!='packed':ledger.fail('箱内核对只处理未交接的待封箱箱，请先独立退回待封箱')
        expected=value in {i['serial'] for i in box['fields']['items']}
        return {'kind':'serial','item':{'id':value,'label':value},'warning':'' if expected else '已记录清单外单件，请保留错件差异并处理；不会自动替换原SN。','checked_at':shipments.c.stamp()}
    if value not in {i['serial'] for i in box['fields']['items']}: ledger.fail('该单件不属于当前包装箱，未加入签收清单')
    if value in box['receipts']: ledger.fail('该单件已有签收凭证，不能重复签收')
    detail=shipments.view(db,wms,mf,body.box_id,user,book)
    if 'receive' not in detail['allowed_actions']: ledger.fail('当前状态或身份不能登记逐件签收',403)
    return {'kind':'serial','item':{'id':value,'label':value},'box_id':body.box_id,'checked_at':shipments.c.stamp()}


def label(db,wms,mf,user,ident,book=None):
    book=book or ledger.book(db); b=book['boxes'].get(ident)
    if not b: ledger.fail('包装箱不存在',404)
    d=shipments.view(db,wms,mf,ident,user,book)
    if b['phase']=='void': ledger.fail('原箱已作废，不能再生成有效箱标签')
    if d['contents_difference']['missing'] or d['contents_difference']['unexpected']:ledger.fail('原箱尚有缺件或错件差异，不能生成当前箱标签')
    if not d['source_current']: ledger.fail('当前原依据需处理，请核对原箱后再生成标签')
    origins=[]
    for i in b['fields']['items']:
        if i['origin_box_id']:
            original=book['boxes'][i['origin_box_id']]
            origins.append({'serial':i['serial'],'origin_serial':i['origin_serial'],'box_id':original['id'],
                'box_number':original['fields']['box_number'],'dispatch_id':original['fields']['dispatch_id'],
                'dispatch_number':original['source']['dispatch']['出库单号']})
    return {'box':ledger.summary(b),'code':f"HM1|shipping_box|{ident}|{b['fingerprint']}",
            'serials':[i['serial'] for i in b['fields']['items']], 'origins':origins,
            'checked_at':shipments.c.stamp(),'basis':'箱标签用于身份识别；扫码后重新核对当前原单、状态与补发履历。不是发货或签收凭证。'}
