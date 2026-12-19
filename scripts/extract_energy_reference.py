from pathlib import Path
from decimal import Decimal
import json,hashlib
from openpyxl import load_workbook
root=Path(__file__).resolve().parents[1];source=Path('/Users/xiongjianbin/MAC-400G/项目资料/自研硬件项目/小洲云/方案/SMT设备功耗电气负荷5.22(2).xlsx')
f=load_workbook(source,data_only=False,read_only=True);v=load_workbook(source,data_only=True,read_only=True);ws=f['Sheet1'];cache=v['Sheet1'];catalog=json.loads((root/'backend/app/manufacturing/catalog.json').read_text())
rows=[]
for i in range(11,102):
 name=ws[f'A{i}'].value
 rows.append({'row':i,'name':name,'quantity':ws[f'B{i}'].value,'voltage':ws[f'C{i}'].value,'declared_power':ws[f'E{i}'].value,'numeric_power':ws[f'G{i}'].value,'total_formula':ws[f'H{i}'].value,'cached_total':cache[f'H{i}'].value,'air':ws[f'I{i}'].value,'area':ws[f'K{i}'].value,'candidate_equipment_ids':[e['id'] for e in catalog['equipment'] if e['name']==name],'anchor':f'Sheet1!A{i}:K{i}'})
checks=[]
for row in rows:
 if isinstance(row['total_formula'],str) and row['total_formula'].startswith('='):
  expected=Decimal(str(row['quantity']))*Decimal(str(row['numeric_power']));checks.append({'row':row['row'],'quantity_times_numeric':str(expected),'cached_matches':expected==Decimal(str(row['cached_total']))})
assert len(rows)==91 and all(c['cached_matches'] for c in checks)
result={'document':{'id':'ENERGY-LOAD-001','filename':source.name,'relative_path':'方案/'+source.name,'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'bytes':source.stat().st_size},'sheet':'Sheet1','basis':'安装设计负荷参考。未取得批准适用性及现场计量依据，不将功率、表中合计或缓存结果当作实际电量。候选设备仅按名称相同关联，未确认型号和安装实例。','rows':rows,'checks':checks,'findings':[{'anchor':'Sheet1!E11:E101','text':'W、kW、伏安及kVA混用，数值列未逐项声明单位，不能直接当作统一有功功率求和。'},{'anchor':'Sheet1!H102','text':'原公式SUM(H12:H101)不含第11行上板机；保留原公式和缓存，不修订原表。'},{'anchor':'Sheet1!E15:G16','text':'两种贴片机文字4.9kVA，数值列5000；单位与取值口径需核查。'},{'anchor':'Sheet1!E25:G25','text':'波峰焊文字10.8kW，数值列11000；需确认取整与负荷口径。'},{'anchor':'Sheet1!E53:G54','text':'显微镜文字150W/数值400，电脑文字120W/数值400，口径不一致。'},{'anchor':'Sheet1!E61:G61','text':'烧录电脑文字120W，数值列400，需核查。'},{'anchor':'Sheet1!G124','text':'除湿数量合计SUM(G113:G123)包含之前空调项目。'},{'anchor':'Sheet1!G128:L128','text':'暂定设备数量合计SUM(G116:G126)跨前组，功率合计只含L126，未含L127柜式风机。'}]}
(root/'backend/app/manufacturing/energy_load_reference.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print('91 original load rows; row multiplication caches checked; 8 source findings retained; no normalized energy total')
