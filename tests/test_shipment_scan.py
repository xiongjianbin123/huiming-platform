import json,unittest
from unittest.mock import patch
import test_shipments as fixture
from app.manufacturing import shipment_scan,shipments
from app.models.shipment import ShipmentBox

class ShipmentScanTests(unittest.TestCase):
    def setUp(self):self.f=fixture.ShipmentTests();self.f.setUp();self.c=self.f.c
    def tearDown(self):self.f.tearDown()
    def scan(self,code,purpose='pack',status=200,**fields):
        body={'code':code,'purpose':purpose}
        if purpose=='pack':body|={'order_id':1,'package_id':self.f.packet['id']}
        r=self.c.post('/s/scan',json=body|fields);self.assertEqual(r.status_code,status,r.text);self.assertEqual(r.headers['cache-control'],'no-store');return r
    def test_exact_serial_typed_unit_label_and_no_stock_write(self):
        from app.models.inventory import Inventory
        with self.f.f.f.erp_session() as d:before=shipments.m.snapshot(d.get(Inventory,3))
        for value in ('EXEC-001','HM1|unit|EXEC-001'):
            r=self.scan(value);self.assertEqual(r.json()['item']['id'],'EXEC-001')
        with self.f.f.f.erp_session() as d:self.assertEqual(before,shipments.m.snapshot(d.get(Inventory,3)));self.assertEqual(d.query(ShipmentBox).count(),0)
    def test_prefix_case_foreign_order_and_packet_not_guessed(self):
        for value in ('EXEC-00','exec-001','OTHER-001'):self.scan(value,status=409)
        self.scan('EXEC-001',status=404,order_id=999)
        self.scan('EXEC-001',status=409,package_id=999)
    def test_serial_occupied_void_release_and_label_never_reused(self):
        b,_=self.f.create(self.f.plan(('EXEC-001',)));self.scan('EXEC-001',status=409)
        code=self.c.get(f"/s/{b['id']}/label").json()['code'];self.f.act(b['id'],'void')
        self.scan('EXEC-001');self.assertEqual(self.c.get(f"/s/{b['id']}/label").status_code,409)
        self.assertEqual(self.scan(code,'locate').json()['box']['phase'],'void')
    def test_box_code_stable_across_events_and_exact_scope(self):
        b,_=self.f.create();first=self.c.get(f"/s/{b['id']}/label").json();self.f.ship(b['id']);after=self.c.get(f"/s/{b['id']}/label").json()
        self.assertEqual(first['code'],after['code']);self.assertEqual(after['box']['phase'],'shipped')
        for code in (after['code'],'SYN-BOX-1','EXEC-001'):
            self.assertEqual(self.scan(code,'locate').json()['box']['id'],b['id'])
        self.scan(first['code'],'locate',409,order_id=999);self.scan(first['code'],'locate',409,dispatch_id=999)
        self.scan(first['code'][:-1]+('a' if first['code'][-1]!='a' else 'b'),'locate',404)
    def test_box_code_cannot_receive_all_units(self):
        b,_=self.f.create();self.f.ship(b['id']);self.f.user(2)
        code=self.c.get(f"/s/{b['id']}/label").json()['code']
        self.scan(code,'receive',422,box_id=b['id']);self.assertEqual(self.f.read(b['id'])['received_units'],0)
    def test_receipt_scope_current_identity_duplicate_and_no_automatic_commit(self):
        b,_=self.f.create();self.f.ship(b['id'])
        self.scan('EXEC-001','receive',403,box_id=b['id']);self.f.user(2)
        self.scan('EXEC-002','receive',box_id=b['id']);self.assertEqual(self.f.read(b['id'])['received_units'],0)
        self.scan('EXEC-999','receive',409,box_id=b['id'])
        self.f.act(b['id'],'receive',serials=['EXEC-001'],received_by='隔离签收员')
        self.scan('EXEC-001','receive',409,box_id=b['id']);self.scan('EXEC-002','receive',box_id=b['id'])
    def test_current_source_failure_blocks_pack_and_print_keeps_actual_receipt_scan(self):
        b,_=self.f.create();self.f.ship(b['id']);self.f.user(2)
        with patch.object(shipments.quality,'connection',side_effect=shipments.quality.Unreadable()):
            self.assertEqual(self.c.get(f"/s/{b['id']}/label").status_code,409)
            self.scan('EXEC-001','receive',box_id=b['id'])
        self.assertEqual(self.f.read(b['id'])['received_units'],0)
    def test_bad_control_url_bulk_oversized_and_type_fail_closed(self):
        for code in ('http://evil.example/EXEC-001','EXEC-001\nEXEC-002','EXEC-001\t','HM1|unit|EXEC-001|OTHER','HM1|equipment|EXEC-001','a'*181,'HM1|shipping_box|9223372036854775808|'+'a'*64):self.scan(code,status=422)
        self.assertEqual(self.c.post('/s/scan',json={'purpose':'receive','code':'EXEC-001'}).status_code,422)
    def test_ledger_corruption_never_makes_scan_or_label_usable(self):
        b,_=self.f.create()
        with self.f.f.f.erp_session() as d:d.get(ShipmentBox,b['id']).dispatch_id=999;d.commit()
        self.scan('EXEC-001','locate',409);self.assertEqual(self.c.get(f"/s/{b['id']}/label").status_code,409)
    def test_label_has_exact_original_dispatch_and_replacement_relationship(self):
        b,_=self.f.create(self.f.plan(('EXEC-001',)));self.f.ship(b['id'])
        r,_=self.f.act(b['id'],'report_exception',serials=['EXEC-001'],reason_type='lost');self.f.user(2)
        a,_=self.f.act(b['id'],'approve_replacement',incident_id=r.json()['event_id']);self.f.user(1);self.f.dispatch(2)
        new,_=self.f.create(self.f.plan(('EXEC-002',),mode='replacement',dispatch_id=2,dispatch_link_id=None,box_number='SYN-REPLACEMENT',items=[{'serial':'EXEC-002','origin_box_id':b['id'],'origin_serial':'EXEC-001','authorization_id':a.json()['event_id']}]))
        r=self.c.get(f"/s/{new['id']}/label");self.assertEqual(r.status_code,200);v=r.json()
        self.assertEqual(v['box']['dispatch_id'],2);self.assertEqual(v['origins'][0],{'serial':'EXEC-002','origin_serial':'EXEC-001','box_id':b['id'],'box_number':'SYN-BOX-1','dispatch_id':1,'dispatch_number':'SYN-D-1'})
        self.assertNotIn('actor_role',r.text);self.assertNotIn('password',r.text)
    def test_employee_and_customer_do_not_gain_scan_or_label_privileges(self):
        b,_=self.f.create();self.f.f.f.user.is_admin=False
        self.assertEqual(self.c.post('/s/scan',json={'purpose':'locate','code':'EXEC-001'}).status_code,403)
        r=self.c.get(f"/s/{b['id']}/label");self.assertEqual(r.status_code,403);self.assertEqual(r.headers['cache-control'],'no-store')
    def test_literal_full_box_number_does_not_inherit_serial_format_or_length_limit(self):
        box_number='合成箱 / '+('A'*105)
        b,_=self.f.create(self.f.plan(('EXEC-001',),box_number=box_number))
        self.assertEqual(self.scan(box_number,'locate').json()['box']['id'],b['id'])
        self.scan('https://example.test/box','locate',422)
