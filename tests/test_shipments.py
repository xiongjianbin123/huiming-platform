import json
import unittest
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.orm import Session

import test_order_control as fixture
from app.manufacturing import order_links, stock_documents, shipments as m
from app.manufacturing.store import connection
from app.models.wms import WmsUser
from app.models.forecast import Forecast
from app.models.dispatch import Dispatch
from app.models.inventory import Inventory
from app.models.shipment import ShipmentBox, ShipmentEvent, ShipmentReservation
from app.schemas.stock_document import StockDocumentConfirm
from app.schemas.order_link import LinkCreate, LinkAction
from app.schemas.shipment import PackingCreate
from app.routers import shipments


class ShipmentTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.OrderControlTests(); self.f.setUp(); self.c = self.f.f.client
        self.f.f.app.include_router(shipments.router, prefix='/s')
        with self.f.f.wms_session() as db:
            db.add_all([WmsUser(id=2,username='ship-review',display_name='隔离独立核对员',password_hash='synthetic-only',is_admin=True,is_active=True),WmsUser(id=3,username='ship-third',display_name='隔离第三核对员',password_hash='synthetic-only',is_admin=True,is_active=True)]);db.commit()
        self.ready = [self.f.release(), self.release('EXEC-002')]
        self.packet = self.make_packet([r['id'] for r in self.ready])
        self.user(1)
        with self.f.f.erp_session() as db:
            db.add_all([Forecast(id=1,单据编号='SYN-SALES',客户名称='隔离客户',物料编码='ERP-S001',数量=3,单位='个'),
                        Inventory(id=3,物料编码='ERP-S001',单位='个',仓库编码='SYN-W',仓库名称='隔离成品仓',库位='SYN-A',现有数量=10,可用库存=10,冻结数量=0)]);db.commit()
        self.dispatch(1, '2')
        with self.f.f.erp_session() as db, self.f.f.wms_session() as wms:
            def associate(kind, parent=None):
                p=order_links.preview(db,1,kind,1)
                b=LinkCreate(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],kind=kind,source_id=1,parent_id=parent,quantity='2',unit='个',reference='SYN-REFERENCE',evidence='隔离合成原行关联依据',counterparty='隔离客户',unit_confirmed=True)
                ident=order_links.create(db,wms,1,b,self.f.f.user)['request']['id']
                self.user(2);v=order_links.detail(db,wms,ident,self.f.f.user)
                order_links.act(db,wms,ident,LinkAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action='approve',evidence='隔离独立原单关联核对'),self.f.f.user);self.user(1)
                return ident
            sales=associate('forecast');self.link=associate('dispatch',sales)
    def tearDown(self): self.f.tearDown()
    def user(self, ident):
        with self.f.f.wms_session() as db:
            u=db.get(WmsUser,ident)
            self.f.f.user.__dict__.update({k:getattr(u,k) for k in ('id','username','display_name','is_admin','is_active','created_at')})
    def release(self, serial):
        self.f.f.complete(self.f.f.unit(serial,route=True));d=self.f.f.submit(serial)
        self.f.f.user.username='independent-check-'+serial
        r=self.c.post(f"/m/releases/{d['id']}/actions",json={'request_id':str(uuid4()),'revision':d['revision'],'action':'approve','snapshot_sha256':d['snapshot_sha256'],'evidence':'隔离独立逐件放行核验'})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def make_packet(self, ids, reference='SYN-PACKET-ALL'):
        self.f.f.user.username='packet-author'
        r=self.c.post('/m/delivery',json={'request_id':str(uuid4()),'title':'隔离逐件交付资料','recipient_label':'隔离客户','document_reference':reference,'public_note':'合成验收，非业务事实','release_ids':ids});self.assertEqual(r.status_code,201,r.text);p=r.json()
        for action,name in (('submit','packet-submitter'),('review','packet-reviewer')):
            self.f.f.user.username=name
            r=self.c.post(f"/m/delivery/{p['id']}/actions",json={'request_id':str(uuid4()),'revision':p['revision'],'action':action,'content_sha256':p['content_sha256'],'reference':'SYN-CHECK','evidence':'隔离核对产品及客户资料'});self.assertEqual(r.status_code,200,r.text);p=r.json()
        return p
    def dispatch(self, ident, quantity='1', customer='隔离客户'):
        with self.f.f.erp_session() as db:
            db.add(Dispatch(id=ident,出库单号=f'SYN-D-{ident}',客户名称=customer,物料编码='ERP-S001',出库数量=quantity,仓库编码='SYN-W',仓库名称='隔离成品仓',库位='SYN-A',单据状态='已审核'));db.commit()
            p=stock_documents.preview(db,'dispatch',ident)
            stock_documents.confirm(db,'dispatch',ident,StockDocumentConfirm(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=[{'inventory_id':3,'quantity':quantity}],unit_confirmed=True,evidence='隔离真实操作路径出库回执'),self.f.f.user)
    def plan(self, serials=('EXEC-001','EXEC-002'), **changes):
        return {'order_id':1,'dispatch_id':1,'dispatch_link_id':self.link,'package_id':self.packet['id'],'box_number':'SYN-BOX-1','mode':'initial','items':[{'serial':s} for s in serials],'unit_confirmed':True,'reference':'SYN-PACK','evidence':'隔离核对实物箱号及逐件条码'}|changes
    def create(self, plan=None):
        p=plan or self.plan();r=self.c.post('/s/preview',json=p);self.assertEqual(r.status_code,200,r.text)
        b=p|{'request_key':str(uuid4()),'expected_fingerprint':r.json()['expected_fingerprint']}
        r=self.c.post('/s',json=b,headers={'X-HM-Actor-ID':str(self.f.f.user.id)});self.assertEqual(r.status_code,201,r.text)
        return r.json(),b
    def read(self, ident):
        r=self.c.get('/s/'+str(ident));self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['cache-control'],'no-store');return r.json()
    def act(self, ident, action, code=200, **fields):
        d=self.read(ident)
        b={'request_key':str(uuid4()),'expected_fingerprint':d['expected_fingerprint'],'action':action,'reference':'SYN-'+str(uuid4()),'evidence':'隔离合成实物交付原始凭证',**fields}
        r=self.c.post(f'/s/{ident}/actions',json=b,headers={'X-HM-Actor-ID':str(self.f.f.user.id)})
        self.assertEqual(r.status_code,code,r.text);return r,b
    def ship(self, ident):
        self.user(2);self.act(ident,'seal');self.user(1);self.act(ident,'ship',carrier='隔离承运方',tracking_number='SYN-TRACK-001')

    def test_box_seal_ship_partial_receive_and_no_additional_stock_accounting(self):
        with self.f.f.erp_session() as db:before=m.m.snapshot(db.get(Inventory,3))
        b,_=self.create();self.assertEqual(self.read(b['id'])['phase'],'packed')
        self.ship(b['id']);self.user(2);self.act(b['id'],'receive',serials=['EXEC-001'],received_by='隔离客户签收员')
        d=self.read(b['id']);self.assertEqual(d['phase'],'shipped');self.assertEqual(d['received_units'],1)
        self.act(b['id'],'receive',serials=['EXEC-002'],received_by='隔离客户签收员')
        self.assertEqual(self.read(b['id'])['phase'],'delivered')
        with self.f.f.erp_session() as db:self.assertEqual(before,m.m.snapshot(db.get(Inventory,3)))
    def test_serial_reserved_until_void_and_box_number_never_reused(self):
        b,_=self.create(self.plan(('EXEC-001',)))
        r=self.c.post('/s/preview',json=self.plan(('EXEC-001',),box_number='SYN-BOX-2'));self.assertEqual(r.status_code,409)
        self.act(b['id'],'void');self.assertEqual(self.read(b['id'])['phase'],'void')
        r=self.c.post('/s/preview',json=self.plan(('EXEC-002',)));self.assertEqual(r.status_code,409)
        self.create(self.plan(('EXEC-001',),box_number='SYN-BOX-2'))
    def test_idempotency_and_unknown_request_lookup_are_actor_bound(self):
        b,body=self.create()
        r=self.c.post('/s',json=body,headers={'X-HM-Actor-ID':'1'});self.assertTrue(r.json()['replayed'])
        self.assertEqual(self.c.get('/s/requests/'+body['request_key']).json()['id'],b['id'])
        self.user(2);self.assertEqual(self.c.get('/s/requests/'+body['request_key']).status_code,404)
        self.user(1);self.assertEqual(self.c.post('/s',json=body|{'box_number':'CHANGED'},headers={'X-HM-Actor-ID':'1'}).status_code,409)
    def test_self_seal_receive_and_duplicate_receipt_are_rejected(self):
        b,_=self.create();self.act(b['id'],'seal',code=403);self.ship(b['id'])
        self.act(b['id'],'receive',code=403,serials=['EXEC-001'],received_by='原交接人')
        self.user(2);r,body=self.act(b['id'],'receive',serials=['EXEC-001'],received_by='隔离客户')
        self.assertTrue(self.c.post(f"/s/{b['id']}/actions",json=body,headers={'X-HM-Actor-ID':'2'}).json()['replayed'])
        self.act(b['id'],'receive',code=409,serials=['EXEC-001'],received_by='隔离客户')
    def test_changed_release_blocks_handoff_but_not_historical_receipt(self):
        b,_=self.create();self.user(2);self.act(b['id'],'seal');self.user(1)
        with connection() as db:db.execute("UPDATE units SET lot='CHANGED' WHERE id='EXEC-001'")
        self.assertFalse(self.read(b['id'])['source_current']);self.act(b['id'],'ship',code=403,carrier='隔离承运',tracking_number='SYN-TRACK')
    def test_replacement_requires_new_stock_receipt_and_independent_authorization(self):
        b,_=self.create(self.plan(('EXEC-001',)));self.ship(b['id'])
        r,_=self.act(b['id'],'report_exception',serials=['EXEC-001'],reason_type='lost');incident=r.json()['event_id']
        self.act(b['id'],'approve_replacement',code=403,incident_id=incident)
        self.user(2);approval,_=self.act(b['id'],'approve_replacement',incident_id=incident);self.user(1)
        self.dispatch(2)
        plan=self.plan(('EXEC-002',),mode='replacement',dispatch_id=2,dispatch_link_id=None,box_number='SYN-REPLACEMENT',items=[{'serial':'EXEC-002','origin_box_id':b['id'],'origin_serial':'EXEC-001','authorization_id':approval.json()['event_id']}])
        replaced,_=self.create(plan);self.ship(replaced['id'])
        d=self.read(b['id']);self.assertEqual(d['items'][0]['replacement']['serial'],'EXEC-002')
        self.act(b['id'],'revoke_replacement',code=403,incident_id=incident)
        self.user(2);self.act(b['id'],'revoke_replacement',code=409,incident_id=incident)

    def test_parallel_packing_one_serial_only_one_commit_and_exact_replay(self):
        plan=self.plan(('EXEC-001',));p=self.c.post('/s/preview',json=plan).json()
        bodies=[plan|{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'box_number':plan['box_number']} for _ in range(2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda b:self.c.post('/s',json=b,headers={'X-HM-Actor-ID':'1'}),bodies))
        self.assertEqual(sorted(r.status_code for r in results),[201,409])
        with self.f.f.erp_session() as db:
            self.assertEqual(db.query(ShipmentBox).count(),1);self.assertEqual(db.query(ShipmentReservation).count(),1)
    def test_same_nonce_parallel_create_is_exactly_one_box(self):
        plan=self.plan(('EXEC-001',));p=self.c.post('/s/preview',json=plan).json();body=plan|{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint']}
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:self.c.post('/s',json=body,headers={'X-HM-Actor-ID':'1'}),range(2)))
        self.assertTrue(all(r.status_code==201 for r in results));self.assertEqual(len({r.json()['id'] for r in results}),1)
        self.assertEqual(sum(r.json()['replayed'] for r in results),1)
    def test_stock_receipt_missing_wrong_customer_and_wrong_unit_never_create(self):
        with self.f.f.erp_session() as db:db.add(Dispatch(id=7,出库单号='SYN-NO-PROOF',客户名称='隔离客户',物料编码='ERP-S001',出库数量=1,单据状态='已确认'));db.commit()
        self.assertEqual(self.c.post('/s/preview',json=self.plan(dispatch_id=7)).status_code,409)
        with self.f.f.erp_session() as db:
            row=db.get(Dispatch,1);row.客户名称='另一个客户';db.commit()
        self.assertEqual(self.c.post('/s/preview',json=self.plan()).status_code,409)
        with self.f.f.erp_session() as db:self.assertEqual(db.query(ShipmentBox).count(),0)
    def test_malformed_reservation_or_original_event_is_not_treated_as_free(self):
        b,_=self.create(self.plan(('EXEC-001',)))
        with self.f.f.erp_session() as db:db.query(ShipmentReservation).delete();db.commit()
        r=self.c.post('/s/preview',json=self.plan(('EXEC-001',),box_number='OTHER-BOX'))
        self.assertEqual(r.status_code,409)
        self.assertEqual(self.c.get('/s').status_code,409)
    def test_exact_request_recovery_checks_full_indexed_ledger(self):
        b,body=self.create()
        with self.f.f.erp_session() as db:
            db.get(ShipmentBox,b['id']).dispatch_id=999;db.commit()
        self.assertEqual(self.c.get('/s/requests/'+body['request_key']).status_code,409)
        self.assertEqual(self.c.post('/s',json=body,headers={'X-HM-Actor-ID':'1'}).status_code,409)
        with self.f.f.erp_session() as db:
            self.assertEqual(db.query(ShipmentBox).count(),1)
            self.assertEqual(db.query(ShipmentReservation).count(),2)
    def test_history_read_is_immutable_and_tampered_event_is_controlled(self):
        b,_=self.create();self.ship(b['id'])
        with self.f.f.erp_session() as db:before=[(r.id,r.fingerprint) for r in db.query(ShipmentEvent)]
        self.read(b['id']);self.c.get('/s');self.c.get(f"/s/{b['id']}/events")
        with self.f.f.erp_session() as db:
            self.assertEqual(before,[(r.id,r.fingerprint) for r in db.query(ShipmentEvent)])
            db.query(ShipmentEvent).first().payload='PRIVATE-DAMAGED';db.commit()
        r=self.c.get('/s');self.assertEqual(r.status_code,409);self.assertNotIn('PRIVATE-DAMAGED',r.text)
    def test_historical_receipt_can_be_recorded_when_manufacturing_is_unreadable(self):
        b,_=self.create();self.ship(b['id']);self.user(2)
        with patch.object(m.quality,'connection',side_effect=m.quality.Unreadable()):
            self.assertFalse(self.read(b['id'])['source_current'])
            self.act(b['id'],'receive',serials=['EXEC-001','EXEC-002'],received_by='实际签收方')
            self.assertEqual(self.read(b['id'])['phase'],'delivered')
    def test_inactive_packer_cannot_strand_unshipped_serials(self):
        b,_=self.create(self.plan(('EXEC-001',)))
        with self.f.f.wms_session() as db:db.get(WmsUser,1).is_active=False;db.commit()
        self.user(2);self.assertFalse(self.read(b['id'])['source_current']);self.act(b['id'],'void')
        self.assertEqual(self.read(b['id'])['phase'],'void')
    def test_missing_manufacturing_denies_seal_but_safe_void_remains(self):
        b,_=self.create();self.user(2)
        with patch.object(m.quality,'connection',side_effect=m.quality.Unreadable()):
            self.act(b['id'],'seal',code=503);self.act(b['id'],'void')
    def test_original_lost_unit_arrives_blocks_pending_replacement_and_can_be_revoked(self):
        b,_=self.create(self.plan(('EXEC-001',)));self.ship(b['id'])
        r,_=self.act(b['id'],'report_exception',serials=['EXEC-001'],reason_type='lost');incident=r.json()['event_id']
        self.user(2);approval,_=self.act(b['id'],'approve_replacement',incident_id=incident);self.user(1);self.dispatch(2)
        replacement,_=self.create(self.plan(('EXEC-002',),mode='replacement',dispatch_id=2,dispatch_link_id=None,box_number='REPLACEMENT-ARRIVAL',items=[{'serial':'EXEC-002','origin_box_id':b['id'],'origin_serial':'EXEC-001','authorization_id':approval.json()['event_id']}]))
        self.user(2);self.act(replacement['id'],'seal');self.act(b['id'],'receive',serials=['EXEC-001'],received_by='补签原收货方')
        self.user(1);self.act(replacement['id'],'ship',code=403,carrier='隔离承运',tracking_number='SYN-TRACK')
        self.user(2);self.act(replacement['id'],'unseal');self.act(replacement['id'],'void');self.act(b['id'],'revoke_replacement',incident_id=incident)
    def test_replacement_cannot_reuse_preexisting_outbound_receipt(self):
        self.dispatch(2);b,_=self.create(self.plan(('EXEC-001',)));self.ship(b['id'])
        r,_=self.act(b['id'],'report_exception',serials=['EXEC-001'],reason_type='lost');self.user(2)
        approved,_=self.act(b['id'],'approve_replacement',incident_id=r.json()['event_id']);self.user(1)
        p=self.plan(('EXEC-002',),mode='replacement',dispatch_id=2,dispatch_link_id=None,box_number='REUSE-OLD',items=[{'serial':'EXEC-002','origin_box_id':b['id'],'origin_serial':'EXEC-001','authorization_id':approved.json()['event_id']}])
        self.assertEqual(self.c.post('/s/preview',json=p).status_code,409)
    def test_duplicate_replacement_authorization_cannot_be_consumed_twice(self):
        b,_=self.create(self.plan(('EXEC-001',)));self.ship(b['id'])
        r,_=self.act(b['id'],'report_exception',serials=['EXEC-001'],reason_type='damaged');incident=r.json()['event_id'];self.user(2)
        approved,_=self.act(b['id'],'approve_replacement',incident_id=incident);self.user(1);self.dispatch(2,'2')
        third=self.release('EXEC-003');packet=self.make_packet([self.ready[1]['id'],third['id']],'SYN-REPLACEMENT-PACKET');self.user(1)
        p=self.plan(('EXEC-002',),mode='replacement',dispatch_id=2,dispatch_link_id=None,package_id=packet['id'],box_number='REPLACE-ONCE',items=[{'serial':'EXEC-002','origin_box_id':b['id'],'origin_serial':'EXEC-001','authorization_id':approved.json()['event_id']}])
        self.create(p);p['box_number']='REPLACE-TWICE';p['items'][0]['serial']='EXEC-003'
        self.assertEqual(self.c.post('/s/preview',json=p).status_code,409)
    def test_authentication_identity_header_and_invalid_inputs_no_store(self):
        self.assertEqual(self.c.post('/s/preview',json=self.plan(items=[{'serial':'EXEC-001'}]*2)).status_code,422)
        for params in ({'page':0},{'state':'fake'},{'order_id':0}):self.assertEqual(self.c.get('/s',params=params).status_code,422)
        plan=self.plan();p=self.c.post('/s/preview',json=plan).json();body=plan|{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint']}
        self.assertEqual(self.c.post('/s',json=body,headers={'X-HM-Actor-ID':'2'}).status_code,403)
        self.f.f.user.is_admin=False;r=self.c.get('/s');self.assertEqual(r.status_code,403);self.assertEqual(r.headers['cache-control'],'no-store')
        self.f.f.app.dependency_overrides.clear();r=self.c.get('/s');self.assertEqual(r.status_code,401);self.assertEqual(r.headers['cache-control'],'no-store')
    def test_full_history_pagination_checks_approval_older_than_visible_page(self):
        b,_=self.create(self.plan(('EXEC-001',)));self.user(2);self.act(b['id'],'seal')
        for _ in range(14):self.act(b['id'],'unseal');self.act(b['id'],'seal')
        d=self.read(b['id']);self.assertEqual(d['event_total'],29);self.assertEqual(len(d['events']),25)
        first=self.c.get(f"/s/{b['id']}/events?page=1").json()['items'];last=self.c.get(f"/s/{b['id']}/events?page=2").json()['items']
        self.assertEqual(len(last),4);self.assertFalse({e['id'] for e in first}&{e['id'] for e in last})
        with self.f.f.erp_session() as db:
            db.query(ShipmentEvent).order_by(ShipmentEvent.id).first().actor_id=1;db.commit()
        self.assertEqual(self.c.get('/s').status_code,409)

