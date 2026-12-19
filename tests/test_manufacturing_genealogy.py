from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest
from uuid import uuid4
import test_manufacturing as fixture
import test_manufacturing_trace as material_fixture
from app.routers import manufacturing_genealogy
from app.manufacturing.store import connection


class GenealogyTests(unittest.TestCase):
    setUpBase = material_fixture.TraceTests.setUp
    tearDown = material_fixture.TraceTests.tearDown
    create = fixture.ManufacturingTests.create
    batch = material_fixture.TraceTests.batch

    def setUp(self):
        self.setUpBase()
        self.app.include_router(manufacturing_genealogy.router,prefix='/m')
        self.clock = datetime.now(timezone.utc)-timedelta(days=2)

    def object(self, ident='BOARD-001',kind='board'):
        body={'request_id':str(uuid4()),'id':ident,'kind':kind,'name':'隔离测试对象','part_no':'TEST-PART','version_label':'R1','lot':'TEST-LOT','evidence':'隔离测试：核对对象标签'}
        response=self.client.post('/m/genealogy/objects',json=body)
        self.assertEqual(response.status_code,201,response.text)
        return response.json(),body

    def graph(self,kind,ident,as_of=None):
        response=self.client.get(f'/m/genealogy/{kind}/{ident}',params={'as_of':as_of} if as_of else {})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def attach(self,parent,child,happened=None,**overrides):
        body={'request_id':str(uuid4()),'parent_kind':parent['kind'],'parent_id':parent['id'],'child_kind':child['kind'],'child_id':child['id'],'parent_revision':parent['revision'],'child_revision':child['revision'],'occurred_at':happened or self.clock.isoformat(),'evidence':'隔离测试：实际装配标签与时序核对'}|overrides
        return self.client.post('/m/genealogy/attachments',json=body),body

    def remove(self,edge,happened):
        parent=self.graph(edge['parent_kind'],edge['parent_id'])['root'];child=self.graph(edge['child_kind'],edge['child_id'])['root']
        body={'request_id':str(uuid4()),'parent_revision':parent['revision'],'child_revision':child['revision'],'occurred_at':happened,'evidence':'隔离测试：拆出返工依据'}
        return self.client.post(f"/m/genealogy/attachments/{edge['id']}/remove",json=body),body

    def test_object_identity_auth_literal_search_and_missing_refs(self):
        board,body=self.object()
        self.assertEqual(self.client.post('/m/genealogy/objects',json=body).json()['id'],board['id'])
        self.assertEqual(self.client.post('/m/genealogy/objects',json=body|{'name':'其他对象'}).status_code,409)
        self.assertEqual(self.client.post('/m/genealogy/objects',json=body|{'request_id':str(uuid4())}).status_code,409)
        self.create()
        listed=self.client.get('/m/genealogy/objects').json()
        self.assertEqual(len(listed['items']),2)
        self.assertEqual(self.client.get('/m/genealogy/objects',params={'q':'%'}).json()['items'],[])
        self.assertEqual(self.client.get('/m/genealogy/unit/UNKNOWN').status_code,404)
        self.assertEqual(self.client.get('/m/genealogy/unit/TEST-001',params={'as_of':'2030-01-01T00:00:00Z'}).status_code,422)
        self.app.dependency_overrides.clear()
        self.assertEqual(self.client.get('/m/genealogy/objects').status_code,401)
        self.assertEqual(self.client.get('/m/genealogy/board/BOARD-001').status_code,401)

    def test_layered_graph_and_bidirectional_navigation_preserve_current_quality_basis(self):
        board,_=self.object();unit=self.create()|{'kind':'unit'};package,_=self.object('BOX-001','package')
        first,_=self.attach(unit,board);self.assertEqual(first.status_code,201,first.text)
        unit=self.graph('unit',unit['id'])['root']
        second,_=self.attach(package,unit,(self.clock+timedelta(hours=1)).isoformat());self.assertEqual(second.status_code,201,second.text)
        packed=self.graph('package','BOX-001')
        self.assertEqual({n['kind'] for n in packed['nodes']},{'board','unit','package'})
        upward=self.graph('board','BOARD-001')
        self.assertEqual(len(upward['nodes']),3)
        self.assertEqual(len(upward['edges']),2)
        self.assertIn('当前档案状态',upward['quality_basis'])

    def test_unique_parent_revisions_and_packed_content_changes(self):
        board,_=self.object();unit=self.create()|{'kind':'unit'};other=self.create('TEST-002')|{'kind':'unit'};package,_=self.object('BOX-001','package')
        response,body=self.attach(unit,board);self.assertEqual(response.status_code,201)
        self.assertEqual(self.client.post('/m/genealogy/attachments',json=body).status_code,201)
        self.assertEqual(len(self.graph('unit','TEST-001')['edges']),1)
        self.assertEqual(self.client.post('/m/genealogy/attachments',json=body|{'evidence':'其他依据不允许重试'}).status_code,409)
        self.assertEqual(self.attach(other,board)[0].status_code,409)
        unit=self.graph('unit','TEST-001')['root'];self.assertEqual(self.attach(package,unit)[0].status_code,201)
        another,_=self.object('BOARD-002');unit=self.graph('unit','TEST-001')['root']
        response,_=self.attach(unit,another);self.assertEqual(response.status_code,409)
        edge=self.graph('unit','TEST-001')['history'][0]
        self.assertEqual(self.remove(edge,(self.clock+timedelta(hours=1)).isoformat())[0].status_code,409)

    def test_package_cycles_self_reference_and_kind_restrictions(self):
        inner,_=self.object('INNER-001','package');outer,_=self.object('OUTER-001','package');board,_=self.object()
        self.assertEqual(self.attach(inner,inner)[0].status_code,409)
        self.assertEqual(self.attach(inner,board)[0].status_code,422)
        first,_=self.attach(outer,inner);self.assertEqual(first.status_code,201)
        inner=self.graph('package','INNER-001')['root'];outer=self.graph('package','OUTER-001')['root']
        self.assertEqual(self.attach(inner,outer)[0].status_code,409)

    def test_detach_history_as_of_and_replacement_time_guard(self):
        board,_=self.object();unit=self.create()|{'kind':'unit'};other=self.create('TEST-002')|{'kind':'unit'}
        attached,_=self.attach(unit,board);self.assertEqual(attached.status_code,201)
        edge=attached.json()['edges'][0]
        self.assertEqual(self.remove(edge,(self.clock-timedelta(hours=1)).isoformat())[0].status_code,409)
        removed,body=self.remove(edge,(self.clock+timedelta(hours=1)).isoformat());self.assertEqual(removed.status_code,200,removed.text)
        self.assertEqual(self.client.post(f"/m/genealogy/attachments/{edge['id']}/remove",json=body).status_code,200)
        current=self.graph('unit','TEST-001');self.assertEqual(current['edges'],[]);self.assertIsNotNone(current['history'][0]['removal_id'])
        old=self.graph('unit','TEST-001',self.clock.isoformat());self.assertEqual(len(old['edges']),1)
        board=self.graph('board','BOARD-001')['root']
        self.assertEqual(self.attach(other,board,self.clock.isoformat())[0].status_code,409)
        new,_=self.attach(other,board,(self.clock+timedelta(hours=2)).isoformat());self.assertEqual(new.status_code,201,new.text)
        self.assertEqual(len(self.graph('board','BOARD-001')['history']),2)

    def test_material_allocation_counts_board_and_unit_without_mutating_stock(self):
        board,_=self.object();unit=self.create()|{'kind':'unit'};batch,_=self.batch()
        payload={'request_id':str(uuid4()),'revision':0,'lot_id':batch['id'],'quantity':'7','occurred_on':self.clock.date().isoformat(),'evidence':'隔离测试：板件物料装配用量'}
        url='/m/genealogy/boards/BOARD-001/materials'
        response=self.client.post(url,json=payload);self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(self.client.post(url,json=payload).status_code,201)
        material=payload|{'request_id':str(uuid4()),'quantity':'4','revision':0}
        self.assertEqual(self.client.post('/m/units/TEST-001/materials',json=material).status_code,409)
        material['quantity']='3';self.assertEqual(self.client.post('/m/units/TEST-001/materials',json=material).status_code,201)
        lot=self.client.get(f"/m/materials/lots/{batch['id']}").json()
        self.assertEqual(Decimal(lot['linked_quantity']),Decimal(10));self.assertEqual(len(lot['board_links']),1)
        board=self.graph('board','BOARD-001')['root'];unit=self.graph('unit','TEST-001')['root']
        self.assertEqual(self.attach(unit,board)[0].status_code,201)
        root=self.graph('unit','TEST-001');self.assertEqual(len(root['materials']),2)
        self.assertEqual(self.client.post(url,json=payload|{'request_id':str(uuid4()),'revision':2,'quantity':'1'}).status_code,409)
        with self.wms_session() as db:
            from app.models.wms import WmsInventory
            self.assertEqual(db.query(WmsInventory).first().quantity,10)

    def test_historical_material_view_preserves_day_precision_and_excludes_later_days(self):
        board,_=self.object();batch,_=self.batch()
        payload={'request_id':str(uuid4()),'revision':0,'lot_id':batch['id'],'quantity':'1','occurred_on':datetime.now().date().isoformat(),'evidence':'隔离测试：按日登记板件物料'}
        self.assertEqual(self.client.post('/m/genealogy/boards/BOARD-001/materials',json=payload).status_code,201)
        previous=self.graph('board','BOARD-001',self.clock.isoformat())
        self.assertEqual(previous['materials'],[])
        current=self.graph('board','BOARD-001')
        self.assertEqual(current['materials'][0]['time_precision'],'day')
        self.assertIn('日期精度为天',current['material_basis'])

    def test_held_products_cannot_be_packed_and_quality_does_not_disappear(self):
        unit=self.create()|{'kind':'unit'};package,_=self.object('BOX-001','package')
        failed=self.client.post('/m/units/TEST-001/events',json=fixture.ManufacturingTests.event(self,0,'fail')).json()|{'kind':'unit'}
        self.assertEqual(self.attach(package,failed)[0].status_code,409)
        with connection() as db:db.execute("UPDATE units SET status='reviewed' WHERE id='TEST-001'")
        unit=self.graph('unit','TEST-001')['root'];packed,_=self.attach(package,unit);self.assertEqual(packed.status_code,201)
        # Structural change returns the unit to recording, rather than claiming shipping release.
        self.assertEqual(next(n for n in packed.json()['nodes'] if n['kind']=='unit')['status'],'recording')
        with connection() as db:db.execute("UPDATE units SET status='held' WHERE id='TEST-001'")
        outer,_=self.object('OUTER-001','package');package=self.graph('package','BOX-001')['root']
        self.assertEqual(self.attach(outer,package)[0].status_code,409)
        self.assertEqual(next(n for n in self.graph('package','BOX-001')['nodes'] if n['kind']=='unit')['status'],'held')
