from decimal import Decimal
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from app.deps_wms_auth import get_current_wms_admin
from app.models.wms import WmsUser
from app.private_route import PrivateRoute
from app.manufacturing.store import audit, now
from app.manufacturing.routes import encoded, fingerprint
from app.manufacturing.handling_models import PackageBody, HandlingBody, HandlingAction
from app.manufacturing import handling as m

router=APIRouter(route_class=PrivateRoute)
Ident=Annotated[int,Path(ge=1,le=2**63-1)]


@router.get('/handling/lot/{ident}')
def lot(ident:Ident,_user:WmsUser=Depends(get_current_wms_admin)):
    with m.checked() as db:return m.lot_basis(db,ident)


@router.get('/handling/packages')
def directory(q:str=Query('',max_length=100),offset:int=Query(0,ge=0,le=2147483647),lot_id:int|None=Query(None,ge=1,le=2**63-1),_user:WmsUser=Depends(get_current_wms_admin)):
    with m.checked() as db:
        where="instr(lower(p.code||' '||COALESCE(l.supplier,'')||' '||COALESCE(l.supplier_lot,'')),lower(?))>0 AND (? IS NULL OR p.lot_id=?)"
        args=(q,lot_id,lot_id)
        total=db.execute('SELECT COUNT(*) FROM handling_packages p LEFT JOIN material_lots l ON l.id=p.lot_id WHERE '+where,args).fetchone()[0]
        rows=db.execute('SELECT p.id,p.code,p.lot_id FROM handling_packages p LEFT JOIN material_lots l ON l.id=p.lot_id WHERE '+where+' ORDER BY p.id DESC LIMIT 25 OFFSET ?',args+(offset,)).fetchall()
        items=[]
        for row in rows:
            try:
                p=m.package(db,row['id']);history=m.records(db,p)
                items.append({'id':p['id'],'code':p['code'],'lot_id':p['lot_id'],'kind':p['fields']['kind'],'label':p['fields']['label'],'last_record':m.last_record(history),'basis_current':p['basis_current'],'readable':True})
            except (ValueError,TypeError,KeyError,ArithmeticError):items.append(dict(row)|{'readable':False})
        return {'items':items,'total':total,'offset':offset,'has_more':offset+25<total}


@router.get('/handling/packages/{ident}')
def read_package(ident:Ident,scope:Literal['actual','simulation']='actual',offset:int=Query(0,ge=0,le=2147483647),_user:WmsUser=Depends(get_current_wms_admin)):
    with m.checked() as db:return m.detail(db,ident,scope,offset)


@router.post('/handling/packages',status_code=201)
def create_package(body:PackageBody,user:WmsUser=Depends(get_current_wms_admin)):
    f=body.model_dump(mode='json',exclude={'request_id'})
    with m.checked() as db:
        db.execute('BEGIN IMMEDIATE');old=m.previous(db,'handling_packages',body.request_id,user.username,f)
        if old:return m.detail(db,old['id'])
        if db.execute('SELECT 1 FROM handling_packages WHERE code=?',(body.code,)).fetchone():raise HTTPException(409,'该实物包装编号已登记；同批次多个包装需各自独立编号')
        basis=m.lot_basis(db,body.lot_id)
        if basis['sha256']!=body.lot_sha256:raise HTTPException(409,'批次原依据已变化，请重新核对')
        if body.quantity is not None:
            quantity=Decimal(body.quantity)
            for row in db.execute('SELECT id FROM handling_packages WHERE lot_id=?',(body.lot_id,)):
                existing=m.package(db,row['id'])
                if existing['fields']['quantity'] is not None:quantity+=Decimal(existing['fields']['quantity'])
            if basis['fields']['received_quantity'] is not None and quantity>Decimal(basis['fields']['received_quantity']):raise HTTPException(409,'已登记包装数量合计超过原批次登记数量')
        at=now();ident=db.execute('INSERT INTO handling_packages(request_id,code,lot_id,payload,lot_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?)',(str(body.request_id),body.code,body.lot_id,encoded(f),encoded(basis),'',user.username,at)).lastrowid
        sha=fingerprint({'id':ident,'fields':f,'lot':basis,'created_by':user.username,'created_at':at})
        db.execute('UPDATE handling_packages SET content_sha256=? WHERE id=?',(sha,ident));audit(db,'handling_package',ident,'handling_package_create',{'content_sha256':sha,'lot_id':body.lot_id},user.username)
        return m.detail(db,ident)


@router.post('/handling/packages/{ident}/records',status_code=201)
def create_record(ident:Ident,body:HandlingBody,user:WmsUser=Depends(get_current_wms_admin)):
    f=body.model_dump(mode='json',exclude={'request_id'})
    with m.checked() as db:
        db.execute('BEGIN IMMEDIATE');p=m.package(db,ident);history=m.records(db,p)
        old=m.previous(db,'handling_records',body.request_id,user.username,f,'package_id',ident)
        if old:return m.detail(db,ident,'simulation' if body.origin=='simulation' else 'actual')
        if p['revision']!=body.package_revision or p['content_sha256']!=body.package_sha256 or not p['basis_current']:raise HTTPException(409,'包装履历或批次依据已变化，请重新读取后登记')
        catalog=m.catalog_snapshot(f)
        if any(f[k+'_id'] and catalog[k] is None for k in ('equipment','process')):raise HTTPException(422,'设备或工序编号不在三维基地台账中')
        for r in history:
            old_fields=r['fields']
            if body.origin=='import' and old_fields['origin']=='import' and old_fields['external_reference']==body.external_reference:raise HTTPException(409,'该包装原系统记录编号已登记；更正需独立的新依据')
            if old_fields['origin']==body.origin and old_fields['operation']==body.operation and old_fields['started_at']==f['started_at'] and r['status']!='voided':raise HTTPException(409,'该包装相同来源、操作与实际开始时间已登记')
        snap={'id':p['id'],'code':p['code'],'content_sha256':p['content_sha256'],'lot_sha256':p['lot']['sha256']};at=now()
        record_id=db.execute('INSERT INTO handling_records(request_id,package_id,payload,package_snapshot,catalog_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?)',(str(body.request_id),ident,encoded(f),encoded(snap),encoded(catalog),'',user.username,at)).lastrowid
        sha=fingerprint({'id':record_id,'fields':f,'package':snap,'catalog':catalog,'created_by':user.username,'created_at':at})
        db.execute('UPDATE handling_records SET content_sha256=? WHERE id=?',(sha,record_id));db.execute('UPDATE handling_packages SET revision=revision+1 WHERE id=?',(ident,))
        audit(db,'handling_package',ident,'handling_record_create',{'record_id':record_id,'content_sha256':sha},user.username)
        return m.detail(db,ident,'simulation' if body.origin=='simulation' else 'actual')


@router.post('/handling/records/{ident}/actions')
def act(ident:Ident,body:HandlingAction,user:WmsUser=Depends(get_current_wms_admin)):
    f=body.model_dump(mode='json',exclude={'request_id'})
    with m.checked() as db:
        db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT * FROM handling_records WHERE id=?',(ident,)).fetchone()
        if not row:raise HTTPException(404,'原处理记录不存在')
        p=m.package(db,row['package_id']);history=m.records(db,p);r=next(x for x in history if x['id']==ident)
        old=m.previous(db,'handling_actions',body.request_id,user.username,f,'record_id',ident)
        if old:return m.detail(db,p['id'],'simulation' if r['fields']['origin']=='simulation' else 'actual')
        if p['revision']!=body.package_revision or r['revision']!=body.revision or r['content_sha256']!=body.content_sha256:raise HTTPException(409,'原处理记录或包装履历已变化，请重新读取')
        if body.action=='review':
            if r['status']!='pending' or not r['basis_current'] or r['fields']['origin']=='simulation' or user.username in (p['created_by'],r['created_by']):raise HTTPException(409,'需包装登记人和处理记录人之外的管理员核对原标签、适用设备及当前依据；演示不能核对为生产记录')
            state='reviewed'
        elif r['status']!='voided':state='voided'
        else:raise HTTPException(409,'原记录已作废，不能重复处理')
        prior=r['actions'][-1]['content_sha256'] if r['actions'] else r['content_sha256'];at=now()
        sha=fingerprint({'record_id':ident,'fields':f,'actor':user.username,'created_at':at,'previous_sha256':prior})
        db.execute('INSERT INTO handling_actions(request_id,record_id,payload,actor,created_at,previous_sha256,content_sha256) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),ident,encoded(f),user.username,at,prior,sha))
        db.execute('UPDATE handling_records SET status=?,revision=revision+1 WHERE id=?',(state,ident));db.execute('UPDATE handling_packages SET revision=revision+1 WHERE id=?',(p['id'],))
        audit(db,'handling_package',p['id'],'handling_record_'+body.action,{'record_id':ident,'content_sha256':sha},user.username)
        return m.detail(db,p['id'],'simulation' if r['fields']['origin']=='simulation' else 'actual')
