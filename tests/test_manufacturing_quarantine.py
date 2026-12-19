from datetime import datetime, timedelta, timezone
import unittest
from uuid import uuid4
import test_manufacturing as fixture
import test_manufacturing_trace as trace_fixture
import test_manufacturing_genealogy as genealogy_fixture
from app.routers import manufacturing_genealogy, manufacturing_quarantine
from app.models.wms import WmsInventory


class QuarantineTests(unittest.TestCase):
    create = fixture.ManufacturingTests.create
    event = fixture.ManufacturingTests.event
    batch = trace_fixture.TraceTests.batch
    tearDown = trace_fixture.TraceTests.tearDown
    object = genealogy_fixture.GenealogyTests.object
    graph = genealogy_fixture.GenealogyTests.graph
    attach = genealogy_fixture.GenealogyTests.attach
    remove = genealogy_fixture.GenealogyTests.remove

    def setUp(self):
        trace_fixture.TraceTests.setUp(self)
        self.app.include_router(manufacturing_genealogy.router,prefix='/m')
        self.app.include_router(manufacturing_quarantine.router,prefix='/m')
        self.clock = datetime.now(timezone.utc)-timedelta(days=2)

    def board_material(self,board,lot,occurred_on=None):
        body={'request_id':str(uuid4()),'revision':board['revision'],'lot_id':lot['id'],'quantity':'2','occurred_on':occurred_on or (self.clock-timedelta(days=1)).date().isoformat(),'evidence':'隔离测试：板件实际批次关联'}
        result=self.client.post('/m/genealogy/boards/'+board['id']+'/materials',json=body)
        self.assertEqual(result.status_code,201,result.text)
        return result.json()['root'],body

    def hold(self,lot):
        body={'request_id':str(uuid4()),'lot_id':lot['id'],'title':'来料待核查','owner':'隔离测试质量员','detected_at':datetime.now(timezone.utc).isoformat(),'evidence':'隔离测试：报告异常及实际批次标签'}
        result=self.client.post('/m/material-holds',json=body)
        self.assertEqual(result.status_code,201,result.text)
        return result.json(),body

    def action(self,hold,action,**changes):
        body={'request_id':str(uuid4()),'revision':hold['revision'],'action':action,'owner':'隔离测试负责人','evidence':'隔离测试：核对现场处置及检查记录','report_number':'TEST-REPORT-001' if action=='submit' else ''}|changes
        return self.client.post(f"/m/material-holds/{hold['id']}/actions",json=body),body

    def chain(self):
        lot,_=self.batch();board,_=self.object();board,_=self.board_material(board,lot)
        unit=self.create()|{'kind':'unit'};box,_=self.object('BOX-001','package')
        self.assertEqual(self.attach(unit,board)[0].status_code,201)
        unit=self.graph('unit',unit['id'])['root']
        self.assertEqual(self.attach(box,unit,(self.clock+timedelta(hours=1)).isoformat())[0].status_code,201)
        return lot,board,unit,box

    def test_auth_validation_and_duplicate_active_case(self):
        lot,_=self.batch();hold,body=self.hold(lot)
        self.assertEqual(self.client.post('/m/material-holds',json=body).status_code,201)
        self.assertEqual(self.client.post('/m/material-holds',json=body|{'title':'不同原因'}).status_code,409)
        self.assertEqual(self.client.post('/m/material-holds',json=body|{'request_id':str(uuid4())}).status_code,409)
        self.assertEqual(self.client.post('/m/material-holds',json=body|{'request_id':str(uuid4()),'lot_id':999}).status_code,404)
        self.assertEqual(self.client.post('/m/material-holds',json=body|{'request_id':str(uuid4()),'detected_at':'2999-01-01T00:00:00Z'}).status_code,422)
        self.app.dependency_overrides.clear()
        for path in ['/m/material-holds',f"/m/material-holds/{hold['id']}"]:
            self.assertEqual(self.client.get(path).status_code,401)
        self.assertEqual(self.client.post('/m/material-holds',json=body).status_code,401)

    def test_impact_direct_indirect_history_and_time_overlap(self):
        lot,board,unit,box=self.chain();hold,_=self.hold(lot)
        self.assertEqual({item['kind'] for item in hold['objects']},{'board','unit','package'})
        self.assertTrue(all(item['association']=='current' for item in hold['objects']))
        edge=self.graph('package',box['id'])['edges'][-1]
        self.assertEqual(self.remove(edge,(self.clock+timedelta(hours=2)).isoformat())[0].status_code,200)
        edge=self.graph('unit',unit['id'])['edges'][0]
        self.assertEqual(self.remove(edge,(self.clock+timedelta(hours=3)).isoformat())[0].status_code,200)
        objects=self.client.get(f"/m/material-holds/{hold['id']}").json()['objects']
        self.assertEqual({item['kind']:item['association'] for item in objects},{'board':'current','unit':'historical','package':'historical'})
        self.assertEqual(len(self.client.get('/m/units/'+unit['id']).json()['material_holds']),1)
        other,_=self.object('BOX-OTHER','package')
        unit=self.graph('unit',unit['id'])['root']
        self.assertEqual(self.attach(other,unit,(self.clock+timedelta(hours=4)).isoformat())[0].status_code,409)

    def test_prior_disassembly_before_material_use_is_not_inferred_exposure(self):
        lot,_=self.batch();board,_=self.object();unit=self.create()|{'kind':'unit'}
        self.assertEqual(self.attach(unit,board)[0].status_code,201)
        edge=self.graph('unit',unit['id'])['edges'][0]
        self.assertEqual(self.remove(edge,(self.clock+timedelta(hours=1)).isoformat())[0].status_code,200)
        board=self.graph('board',board['id'])['root']
        self.board_material(board,lot,datetime.now(timezone.utc).date().isoformat())
        hold,_=self.hold(lot)
        self.assertEqual([item['kind'] for item in hold['objects']],['board'])

    def test_hold_blocks_board_unit_material_and_attachment_but_not_inspection(self):
        lot,board,unit,box=self.chain();hold,_=self.hold(lot)
        new_board,_=self.object('BOARD-NEW')
        body={'request_id':str(uuid4()),'revision':new_board['revision'],'lot_id':lot['id'],'quantity':'1','occurred_on':self.clock.date().isoformat(),'evidence':'隔离期间不允许新用料'}
        self.assertEqual(self.client.post('/m/genealogy/boards/'+new_board['id']+'/materials',json=body).status_code,409)
        other=self.create('TEST-002')
        self.assertEqual(self.client.post('/m/units/TEST-002/materials',json=body|{'revision':other['revision']}).status_code,409)
        unit=self.client.get('/m/units/'+unit['id']).json()
        result=self.client.post('/m/units/'+unit['id']+'/events',json=self.event(unit['revision'],'pass'))
        self.assertEqual(result.status_code,201,result.text)
        self.assertEqual(len(result.json()['material_holds']),1)
        self.assertEqual(self.client.get('/m/overview').json()['material_affected_units'],1)
        with self.wms_session() as db:self.assertEqual(db.get(WmsInventory,1).quantity,10)

    def test_review_permissions_report_versions_rejection_and_idempotency(self):
        lot,_=self.batch();hold,original=self.hold(lot)
        self.assertEqual(self.action(hold,'approve')[0].status_code,409)
        started,body=self.action(hold,'start');self.assertEqual(started.status_code,200)
        self.assertEqual(self.client.post(f"/m/material-holds/{hold['id']}/actions",json=body).status_code,200)
        self.assertEqual(self.action(hold,'start')[0].status_code,409)
        hold=started.json()
        self.assertEqual(self.action(hold,'submit',report_number='')[0].status_code,422)
        submitted,_=self.action(hold,'submit');hold=submitted.json()
        self.user.is_admin=False
        for action in ['approve','reject']:self.assertEqual(self.action(hold,action)[0].status_code,403)
        self.user.is_admin=True
        rejected,_=self.action(hold,'reject');hold=rejected.json()
        self.assertEqual(hold['status'],'investigating')
        hold=self.action(hold,'submit')[0].json()
        self.assertEqual(self.action(hold,'approve')[0].status_code,403)
        original_actor=self.user.username;self.user.username='independent-quality-reviewer'
        closed,body=self.action(hold,'approve');self.assertEqual(closed.status_code,200)
        self.assertEqual(closed.json()['status'],'closed')
        self.assertEqual(len(closed.json()['events']),5)
        self.assertEqual(self.client.post(f"/m/material-holds/{hold['id']}/actions",json=body).status_code,200)
        self.assertEqual(self.client.post(f"/m/material-holds/{hold['id']}/actions",json=body|{'evidence':'不同审批依据'}).status_code,409)
        self.user.username=original_actor
        self.assertEqual(self.client.post('/m/material-holds',json=original).status_code,201)
        self.assertEqual(self.action(closed.json(),'start')[0].status_code,409)

    def test_closing_one_case_keeps_other_material_hold_and_inspection_failure(self):
        unit=self.create();lot,original=self.batch()
        body={'request_id':str(uuid4()),'revision':0,'lot_id':lot['id'],'quantity':'1','occurred_on':self.clock.date().isoformat(),'evidence':'隔离测试：整机用料'}
        unit=self.client.post('/m/units/'+unit['id']+'/materials',json=body).json()
        second=self.client.post('/m/materials/lots',json=original|{'request_id':str(uuid4()),'supplier_lot':'TEST-LOT-002'}).json()
        unit=self.client.post('/m/units/'+unit['id']+'/materials',json=body|{'request_id':str(uuid4()),'revision':unit['revision'],'lot_id':second['id']}).json()
        hold,_=self.hold(lot);self.hold(second)
        unit=self.client.get('/m/units/'+unit['id']).json()
        unit=self.client.post('/m/units/'+unit['id']+'/events',json=self.event(unit['revision'],'fail')).json()
        hold=self.action(hold,'start')[0].json();hold=self.action(hold,'submit')[0].json();self.user.username='independent-quality-reviewer';self.assertEqual(self.action(hold,'approve')[0].status_code,200)
        after=self.client.get('/m/units/'+unit['id']).json()
        self.assertEqual(after['status'],'held')
        self.assertEqual(len(after['material_holds']),1)
        self.assertEqual(after['material_holds'][0]['lot_id'],second['id'])
        self.assertEqual(self.client.get('/m/overview').json()['material_hold_cases'],1)

    def test_closed_impact_snapshot_does_not_grow_with_later_material_use(self):
        lot,_=self.batch();hold,_=self.hold(lot)
        hold=self.action(hold,'start')[0].json();hold=self.action(hold,'submit')[0].json()
        self.user.username='independent-quality-reviewer'
        closed=self.action(hold,'approve')[0].json()
        self.assertEqual(closed['objects'],[])
        self.assertIsNotNone(closed['impact_captured_at'])
        unit=self.create()
        body={'request_id':str(uuid4()),'revision':0,'lot_id':lot['id'],'quantity':'1','occurred_on':datetime.now(timezone.utc).date().isoformat(),'evidence':'已核验解除隔离后新的实际用料登记'}
        self.assertEqual(self.client.post('/m/units/'+unit['id']+'/materials',json=body).status_code,201)
        self.assertEqual(self.client.get(f"/m/material-holds/{hold['id']}").json()['objects'],[])
        new_case,_=self.hold(lot)
        self.assertEqual(len(new_case['objects']),1)

    def test_inspection_issue_review_does_not_release_material_hold(self):
        unit=self.create();lot,_=self.batch()
        unit=self.client.post('/m/units/'+unit['id']+'/materials',json={'request_id':str(uuid4()),'revision':0,'lot_id':lot['id'],'quantity':'1','occurred_on':self.clock.date().isoformat(),'evidence':'隔离测试：核验独立状态'}).json()
        self.hold(lot)
        unit=self.client.get('/m/units/'+unit['id']).json()
        failed=self.client.post('/m/units/'+unit['id']+'/events',json=self.event(unit['revision'],'fail',occurred_at=self.clock.isoformat())).json()
        issue=failed['issues'][0]
        body={'revision':0,'action':'start','owner':'测试质量员','evidence':'检验异常独立调查'}
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions",json=body).status_code,200)
        self.client.post('/m/units/'+unit['id']+'/events',json=self.event(failed['revision'],'pass',occurred_at=(self.clock+timedelta(hours=1)).isoformat()))
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions",json=body|{'revision':1,'action':'resolve'}).status_code,200)
        reviewed=self.client.get('/m/units/'+unit['id']).json()
        self.assertEqual(reviewed['status'],'reviewed')
        self.assertEqual(len(reviewed['material_holds']),1)
        box,_=self.object('BOX-REVIEW','package')
        self.assertEqual(self.attach(box,reviewed|{'kind':'unit'},datetime.now(timezone.utc).isoformat())[0].status_code,409)


if __name__=='__main__':unittest.main()
