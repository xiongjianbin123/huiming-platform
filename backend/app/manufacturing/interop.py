"""Offline table-field checks only; no outbound transport, inferred IDs or approval."""
from pathlib import Path
from decimal import Decimal
from datetime import datetime
import hashlib,json,re
from fastapi import HTTPException
from app.manufacturing.store import CATALOG,now
DATA=json.loads(Path(__file__).with_name('interop_contracts.json').read_text())
CONTRACTS={c['id']:c for c in DATA['contracts']}
DOCS={d['id']:d for d in DATA['documents']}
EQUIPMENT={e['id']:e for e in CATALOG['equipment']}


def digest(c):return hashlib.sha256(json.dumps(c,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def contract(ident):
 if ident not in CONTRACTS:raise HTTPException(404,'字段契约未登记')
 return CONTRACTS[ident]

def reject_constant(value):raise ValueError('non-finite constant')

def pairs(rows):
 result={}
 for key,value in rows:
  if key in result:raise ValueError('duplicate key')
  result[key]=value
 return result

def parse(text):
 try:
  obj=json.loads(text,parse_float=Decimal,object_pairs_hook=pairs,parse_constant=reject_constant)
  if not isinstance(obj,dict):raise ValueError('object required')
  def bounded(v,depth=0):
   if depth>16:raise ValueError('depth')
   if isinstance(v,(dict,list)):
    if len(v)>1000:raise ValueError('size')
    for child in (v.values() if isinstance(v,dict) else v):bounded(child,depth+1)
  bounded(obj);return obj
 except (ValueError,TypeError,RecursionError):raise HTTPException(422,'请提交JSON对象；不接受重复字段、非有限数、超过16层或超过1000项的嵌套集合') from None

def validate(c,text):
 obj=parse(text);errors=[];review=[];checked=[];missing=[];names={f['name'] for f in c['fields']}
 for name in sorted(set(obj)-names):review.append({'field':name,'reason':'原表未声明该字段，需核对接口约定'})
 for f in c['fields']:
  name=f['name'];v=obj.get(name);kind=f['type'];why=[];pending=[]
  if v is None or v=='':
   if f['requirement']=='必选':missing.append(name);errors.append({'field':name,'reason':'原表必选字段缺失或为空'})
   continue
  if name in c.get('unresolved_fields',[]):pending.append('原表与正文的类型说明存在差异，暂不判定该字段格式')
  elif kind=='String':
   if not isinstance(v,str):why.append('原表要求String')
   elif f['length'].isdigit() and len(v)>int(f['length']):why.append('超过原表字符长度 '+f['length'])
   elif re.search(r'YYYY-MM-DD\s+hh:mm:ss',f['description']):
    try:
     if not re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}',v):raise ValueError()
     datetime.strptime(v,'%Y-%m-%d %H:%M:%S')
    except ValueError:why.append('原表时间格式或日历日期无效')
    pending.append('原表时间字符串的时区与现场时钟仍需确认')
  elif kind in ('Int','Long'):
   if type(v) is not int:why.append('原表要求整数，布尔值和字符串不能代替')
   elif f['length'].isdigit() and len(str(abs(v)))>int(f['length']):why.append('超过原表整数长度 '+f['length'])
   else:
    description=f['description']
    if re.search(r'0\s*[-—－]\s*合格',description) and re.search(r'1\s*[-—－]\s*不合格',description) and v not in (0,1):why.append('原表结论编码仅为0或1')
  elif kind.lower()=='decimal':
   if type(v) not in (int,Decimal):why.append('原表要求数值，不接受数值字符串或布尔值')
   else:
    d=Decimal(v);spec=re.fullmatch(r'\(?\s*(\d+)\s*[,，]\s*(\d+)\s*\)?',f['length'])
    if not d.is_finite():why.append('数值必须有限')
    elif spec:
     precision,scale=map(int,spec.groups());digits=list(d.as_tuple().digits);exponent=d.as_tuple().exponent
     while len(digits)>1 and digits[-1]==0:digits.pop();exponent+=1
     if d!=0 and (max(len(digits)+exponent,0)>precision-scale or max(-exponent,0)>scale):why.append('不能精确表示为原表精度 '+f['length']+'；不自动舍入')
    elif f['length'].isdigit():pending.append('原表仅列长度，Decimal的小数精度需确认')
    else:pending.append('原表未明确Decimal精度')
  elif kind in ('Date','Datetime'):
   if not isinstance(v,str):why.append('日期须以字符串提交，具体格式待接口确认')
   pending.append('原日期类型未明确线缆格式和时区，暂未判定日期语义')
  elif kind in ('json','Object'):
   if not isinstance(v,dict):why.append('原表要求JSON对象')
   pending.append('嵌套成员、文件地址和授权范围待核对；未访问URL')
  elif kind=='JsonArray':
   if not isinstance(v,list):why.append('原表要求JSON数组')
   pending.append('数组成员结构待核对')
  else:pending.append('原类型 '+kind+' 不明确，未猜测转换')
  errors.extend({'field':name,'reason':reason} for reason in why);review.extend({'field':name,'reason':reason} for reason in pending)
  if not why and not pending:checked.append(name)
 source_problems=c['problems']
 return {'contract_id':c['id'],'contract_sha256':digest(c),'checked_at':now(),'missing':missing,'errors':errors,'review':review,'source_problems':source_problems,'checked_fields':checked,'provided_fields':len(obj),'declared_fields':len(c['fields']),
         'status':'invalid' if errors else 'needs_review' if review or source_problems else 'table_checks_passed',
         'external_readiness':'not_verified','basis':'仅核对当前原表的必选、基础类型、声明长度和可解析精度。源文件现行性、嵌套成员、业务真实性、外部编码、设备现场映射、日期语义及接入授权需另行核验；未发送或保存报文。'}


def order_candidates(snapshot):
 mapping={'ipoNo':'order_no','materialsCode':'product_code','materialsName':'product_name','productModel':'model','amount':'quantity','planStartDate':'planned_start','planFinishDate':'planned_finish'}
 fields=[];sample={}
 for target,source in mapping.items():
  value=snapshot.get(source)
  if value is not None and value!='':
   fields.append({'field':target,'source_field':source,'value':value,'basis':'当前ERP允许字段，候选对应，未核验外部口径'})
   if target=='amount':
    try:
     d=Decimal(value)
     if not d.is_finite():raise ValueError()
     sample[target]=d
    except (ValueError,ArithmeticError):continue
   else:sample[target]=value
 # Exact Decimal token: do not round through JavaScript/float, or substitute missing data.
 text='{\n'+',\n'.join('  '+json.dumps(k)+': '+(format(v,'f') if isinstance(v,Decimal) and v.is_finite() else json.dumps(v,ensure_ascii=False)) for k,v in sample.items())+'\n}'
 return {'order_id':snapshot['id'],'order_no':snapshot['order_no'],'source_fingerprint':hashlib.sha256(json.dumps(snapshot,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),'fields':fields,'candidate_json':text,'basis':'只列当前ERP直接可读候选字段。厂家与采购方编码、采购行项目ID、单位、物料描述和来源创建时间均不编造；不把人工订单备注、当前时间或平台工序编号替代外部字段。'}
