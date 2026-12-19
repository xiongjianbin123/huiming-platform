"""Fetch licensed UCI archives, preserve originals, and produce a compact read-only explorer.

No application databases are accessed. Derived previews are explicitly labelled.
"""
import csv
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile
from collections import Counter

ROOT = Path(__file__).resolve().parents[1] / 'frontend/public/knowledge'
SOURCES = [
    ('ai4i', 601, 'ai4i+2020+predictive+maintenance+dataset', '预测维护 · AI4I',
     'AI4I 2020 Predictive Maintenance Dataset (2020), UCI Machine Learning Repository, DOI: 10.24432/C5HS5C.',
     '公开合成数据；用于理解故障标签与设备测量的关系，不能推断本厂故障率。'),
    ('secom', 179, 'secom', '半导体质量 · SECOM',
     'McCann, M. & Johnston, A. (2008). SECOM. UCI Machine Learning Repository, DOI: 10.24432/C54305.',
     '公开半导体过程数据，含缺失值；各匿名变量不对应本厂设备测点。'),
    ('steel', 198, 'steel+plates+faults', '缺陷分类 · Steel Plates',
     'Buscema, M., Terzi, S., & Tastle, W. (2010). Steel Plates Faults. UCI Machine Learning Repository, DOI: 10.24432/C5J88N.',
     '公开钢板缺陷数据；用于练习分类分析，不是 PCB 缺陷样本。'),
]

def prepare():
    ROOT.mkdir(parents=True, exist_ok=True)
    result = []
    for key, number, slug, title, attribution, boundary in SOURCES:
        url = f'https://archive.ics.uci.edu/static/public/{number}/{slug}.zip'
        archive = ROOT / f'{key}.zip'
        if not archive.exists():
            with urllib.request.urlopen(url, timeout=45) as response:
                data = response.read(12_000_001)
                if len(data) > 12_000_000:
                    raise ValueError('Unexpected archive size')
            zipfile.ZipFile(io.BytesIO(data)).testzip()
            archive.write_bytes(data)
        data = archive.read_bytes()
        z = zipfile.ZipFile(io.BytesIO(data))
        def read(suffix):
            names = [n for n in z.namelist() if n.endswith(suffix)]
            if len(names) != 1:
                raise ValueError(f'Ambiguous archive member: {suffix}')
            return z.read(names[0]).decode('utf-8-sig')
        if key == 'ai4i':
            rows = list(csv.DictReader(io.StringIO(read('ai4i2020.csv'))))
            columns = ['序号', '类型', '空气温度 K', '过程温度 K', '转速 rpm', '扭矩 Nm', '刀具磨损 min', '原始标签']
            preview = [[r['UDI'], r['Type'], r['Air temperature [K]'], r['Process temperature [K]'], r['Rotational speed [rpm]'], r['Torque [Nm]'], r['Tool wear [min]'], '故障' if r['Machine failure'] == '1' else '未标记故障'] for r in rows]
        elif key == 'secom':
            rows = [r.split() for r in read('secom.data').splitlines() if r.strip()]
            labels = [r.split()[0] for r in read('secom_labels.data').splitlines() if r.strip()]
            assert len(rows) == len(labels)
            columns = ['序号', '变量 1', '变量 2', '变量 3', '变量 4', '缺失测点数', '原始标签']
            preview = [[str(i+1), *[v if v.lower() != 'nan' else '缺失' for v in r[:4]], str(sum(v.lower() == 'nan' for v in r)), '通过' if labels[i] == '-1' else '失败'] for i, r in enumerate(rows)]
        else:
            rows = [r.split() for r in read('Faults.NNA').splitlines() if r.strip()]
            labels = ['Pastry', 'Z_Scratch', 'K_Scratch', 'Stains', 'Dirtiness', 'Bumps', 'Other_Faults']
            columns = ['序号', 'X 最小', 'X 最大', 'Y 最小', 'Y 最大', '像素面积', '原始标签']
            assert all(len(r) == 34 and sum(int(v) for v in r[-7:]) == 1 for r in rows)
            preview = [[str(i+1), *r[:5], labels[r[-7:].index('1')]] for i, r in enumerate(rows)]
        item = dict(id=key, title=title, source=f'https://archive.ics.uci.edu/dataset/{number}/{slug}',
                    attribution=attribution, boundary=boundary, license='CC BY 4.0',
                    license_url='https://creativecommons.org/licenses/by/4.0/',
                    retrieved='2026-10-11', archive=f'/knowledge/{key}.zip',
                    sha256=hashlib.sha256(data).hexdigest(), count=len(rows),
                    labels=dict(Counter(r[-1] for r in preview)), columns=columns,
                    rows=preview, transformation='原始档案保持完整；本预览仅选列、翻译标签并添加行号与缺失计数，保留原标签。'+('独立训练与评价结果见模型评估页，不覆盖本预览原始标签。' if key == 'ai4i' else '本数据预览未运行预测模型。'))
        (ROOT / f'{key}.json').write_text(json.dumps(item, ensure_ascii=False, separators=(',', ':')))
        result.append({k:v for k,v in item.items() if k not in ('rows', 'columns')})
    (ROOT / 'datasets.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    (ROOT / 'ATTRIBUTION.txt').write_text('\n\n'.join(f"{r['attribution']}\n{r['source']}\nCC BY 4.0 — https://creativecommons.org/licenses/by/4.0/\n{r['transformation']}\nSHA256: {r['sha256']}" for r in result))
    print(json.dumps([{'id':r['id'], 'rows':r['count'], 'sha256':r['sha256']} for r in result], indent=2))

if __name__ == '__main__':
    prepare()
