"""Read-only extraction of source DOCX table cells; no approval or protocol inference."""
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import hashlib,json,re
ROOT=Path(__file__).resolve().parents[1]
BASE=Path('/Users/xiongjianbin/MAC-400G/项目资料/自研硬件项目/小洲云')
DIR=BASE/'小洲云工厂/MOM-ERP-MES-EIP智能工厂软件平台/国家电网智慧物联平台互联供'
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
SUPPORTED={'String','Int','Long','Decimal','decimal','Date','Datetime','json','JsonArray','Object'}
CANDIDATES={'A.5':['SZ-PROD-009','SZ-PROD-022'],'A.6':['SZ-PROD-036','SZ-PROD-037'],'A.8':['SZ-PROD-007'],'A.9':['SZ-PROD-012'],'A.10':['SZ-INSP-051'],'A.11':['SZ-INSP-046'],'A.12':['SZ-INSP-052','SZ-INSP-061','SZ-INSP-067'],'A.14':['SZ-PROD-017','SZ-PROD-039'],'A.15':['SZ-PROD-018','SZ-PROD-040','SZ-PROD-042']}

def extract():
 documents=[];contracts=[]
 for path in sorted(DIR.glob('*.docx')):
  code='common' if '第1部分' in path.name else 'electric'
  data=path.read_bytes();documents.append({'id':code,'filename':path.name,'relative_path':str(path.relative_to(BASE)),'sha256':hashlib.sha256(data).hexdigest(),'version':'原件未明确现行版次，适用性待核验'})
  with ZipFile(path) as z:body=ET.fromstring(z.read('word/document.xml')).find('w:body',NS)
  previous='';section='';index=0;groups={}
  for node in body:
   if node.tag.endswith('}p'):
    text=''.join(t.text or '' for t in node.findall('.//w:t',NS)).strip()
    if text:
     previous=text
     if re.match(r'^A\.\d+(?:\.\d+)+\s',text):section=text
    continue
   if not node.tag.endswith('}tbl'):continue
   index+=1
   rows=[[''.join(t.text or '' for t in c.findall('.//w:t',NS)).strip() for c in row.findall('w:tc',NS)] for row in node.findall('w:tr',NS)]
   if not rows or rows[0][0]!='名称':continue
   match=re.search(r'(A\.\d+|表\d+)',previous)
   if not match:raise ValueError('table caption missing')
   key=match.group(1);ident=code+':'+key
   if ident not in groups:
    contract={'id':ident,'document_id':code,'table_code':key,'title':section if key.startswith('A.') else previous,'captions':[],'fields':[],'problems':[],'equipment_ids':CANDIDATES.get(key,[]) if code=='electric' else []}
    groups[ident]=contract;contracts.append(contract)
   contract=groups[ident]
   if ident=='common:A.12' and not contract.get('unresolved_fields'):
    contract['unresolved_fields']=['poItemId'];contract['problems'].append({'field':'poItemId','reason':'正文生产订单信息维护允许用&拼接多个采购行项目ID，但表A.12声明Long；单条与多条表示规则需接口方确认，暂不推测类型转换'})
   contract['captions'].append({'table_index':index,'text':previous})
   header=rows[0]
   for row_index,row in enumerate(rows[1:],2):
    if len(row)!=len(header):raise ValueError('column count differs')
    raw=dict(zip(header,row));name=raw['名称'];kind=raw['类型'];option=raw.get('选项',raw.get('必须',''));length=raw.get('长度',raw.get('长度/精度',raw.get('长度精度','')))
    field={'name':name,'type':kind,'length':length,'requirement':option,'description':raw['说明'],'table_index':index,'row_index':row_index,'caption':previous}
    if name in {f['name'] for f in contract['fields']}:contract['problems'].append({'field':name,'reason':'续表出现同名字段，需核对原件，不合并覆盖'})
    if kind not in SUPPORTED:contract['problems'].append({'field':name,'reason':'原类型 '+kind+' 的格式语义待核验，未自动改写'})
    if option not in ('必选','可选'):contract['problems'].append({'field':name,'reason':'原必填选项未明确，需核对原件'})
    contract['fields'].append(field)
 return {'documents':documents,'contracts':contracts,'basis':'用户本地参考原件的表格提取。不是现行规范认证、已批准映射或对外接口契约。原类型、续表、选项及定位保留；不生成外部编码、测试值、账号或联网状态。'}

if __name__=='__main__':
 result=extract();p=ROOT/'backend/app/manufacturing/interop_contracts.json';p.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'documents':len(result['documents']),'contracts':len(result['contracts']),'fields':sum(len(c['fields']) for c in result['contracts']),'source_problems':sum(len(c['problems']) for c in result['contracts'])}))
