import hashlib,io
from urllib.parse import quote
from fastapi import APIRouter,Depends,Response,HTTPException
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.manufacturing import interop as m,sources
from app.models.wms import WmsUser
from app.routers.manufacturing import Body
from app.routers.manufacturing_engineering import engineering_user,source_state,source_path
router=APIRouter()

class CheckBody(Body):
 contract_sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
 payload_text:str=Field(max_length=65536,min_length=2)

def available(ident):
 c=m.contract(ident);d=m.DOCS[c['document_id']]
 if source_state(d)!='available':raise HTTPException(409,'契约原件已变化或不可读，请重新核对版本后预检')
 return c

@router.get('/interop')
def index(response:Response,user:WmsUser=Depends(engineering_user)):
 response.headers['Cache-Control']='no-store'
 documents=[{k:v for k,v in d.items() if k!='relative_path'}|{'source_state':source_state(d)} for d in m.DATA['documents']]
 contracts=[{k:v for k,v in c.items() if k!='fields'}|{'field_count':len(c['fields']),'required_count':sum(f['requirement']=='必选' for f in c['fields']),'contract_sha256':m.digest(c)} for c in m.DATA['contracts'] if next(d for d in documents if d['id']==c['document_id'])['source_state']=='available']
 return {'documents':documents,'contracts':contracts,'basis':m.DATA['basis'],'external_connection':'not_configured'}

@router.get('/interop/contracts/{ident}')
def detail(ident:str,response:Response,user:WmsUser=Depends(engineering_user)):
 response.headers['Cache-Control']='no-store';c=available(ident)
 return c|{'contract_sha256':m.digest(c),'document':{k:v for k,v in m.DOCS[c['document_id']].items() if k!='relative_path'},'links':[{'id':eid,'name':m.EQUIPMENT[eid]['name'],'href':'/manufacturing?section=equipment&equipment='+eid} for eid in c['equipment_ids']],'association':'仅按原表业务名称建立设备候选，资产/外部设备编码/产品适用关系仍需核验'}

@router.post('/interop/contracts/{ident}/check')
def check(ident:str,body:CheckBody,response:Response,user:WmsUser=Depends(engineering_user)):
 response.headers['Cache-Control']='no-store';c=available(ident)
 if body.contract_sha256!=m.digest(c):raise HTTPException(409,'字段契约已变化，请刷新后核对')
 return m.validate(c,body.payload_text)

@router.get('/interop/production-orders/{order_id}')
def order_candidate(order_id:int,response:Response,user:WmsUser=Depends(engineering_user),erp:Session=Depends(get_db)):
 response.headers['Cache-Control']='no-store';available('common:A.12')
 return m.order_candidates(sources.get_order(erp,order_id))

@router.get('/interop/documents/{ident}/file')
def file(ident:str,user:WmsUser=Depends(engineering_user)):
 d=m.DOCS.get(ident)
 if d is None:raise HTTPException(404,'接口原件未登记')
 try:data=source_path(d).read_bytes()
 except OSError:raise HTTPException(404,'接口原件暂不可用') from None
 if hashlib.sha256(data).hexdigest()!=d['sha256']:raise HTTPException(409,'原件版本已变化，不能作为已登记版本下载')
 return StreamingResponse(io.BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Disposition':"attachment; filename*=UTF-8''"+quote(d['filename'])})
