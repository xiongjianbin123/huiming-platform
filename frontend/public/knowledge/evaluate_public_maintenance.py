"""Offline, reproducible public-data benchmark. Never opens business databases.

Fixed shallow tree; first 60% fit, next 20% choose threshold, final 20% evaluate.
File order is retained but is not asserted to be a real-world chronological split.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import platform
import zipfile
import numpy as np
import sklearn
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ARCHIVE = 'f601f14294bcf190f9d720676b7f0aea46a26cde9ab8ebc7b4f8174d9d26b252'
NUMERIC = ['Air temperature [K]', 'Process temperature [K]', 'Rotational speed [rpm]', 'Torque [Nm]', 'Tool wear [min]']
FEATURE_NAMES = ['类型 H', '类型 L', '类型 M', '空气温度 K', '过程温度 K', '转速 rpm', '扭矩 Nm', '刀具磨损 min']
FEATURE_FIELDS = ['Type', *NUMERIC]
MODEL_CONFIG = dict(max_depth=4, min_samples_leaf=25, class_weight='balanced', random_state=20261011)
THRESHOLDS = [n / 100 for n in range(5, 100, 5)]


def metrics(labels, scores, threshold):
    y = np.asarray(labels, dtype=int); predicted = np.asarray(scores) >= threshold
    if len(y) != len(predicted) or not len(y) or not np.isin(y, [0, 1]).all():
        raise ValueError('Invalid evaluation rows')
    tp = int(np.sum((y == 1) & predicted)); fn = int(np.sum((y == 1) & ~predicted))
    fp = int(np.sum((y == 0) & predicted)); tn = int(np.sum((y == 0) & ~predicted))
    ratio = lambda a, b: a / b if b else None
    return dict(tp=tp, fn=fn, fp=fp, tn=tn, total=len(y), positives=tp+fn,
                precision=ratio(tp,tp+fp), recall=ratio(tp,tp+fn),
                accuracy=(tp+tn)/len(y), f2=ratio(5*tp,5*tp+4*fn+fp),
                false_alarm_rate=ratio(fp,fp+tn), alerted=tp+fp)


def select_threshold(labels, scores):
    curve = [dict(threshold=t, **metrics(labels,scores,t)) for t in THRESHOLDS]
    # Validation only; deterministic ties prefer fewer false alerts, then higher threshold.
    best = max(curve, key=lambda r: (r['f2'] or 0, -r['fp'], r['threshold']))
    return best['threshold'], curve


def load_data(archive):
    data=Path(archive).read_bytes();sha=hashlib.sha256(data).hexdigest()
    if sha != EXPECTED_ARCHIVE: raise ValueError('Public archive changed; review its provenance before re-evaluating')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names=[n for n in z.namelist() if n.endswith('ai4i2020.csv')]
        if len(names)!=1:raise ValueError('Ambiguous dataset member')
        rows=list(csv.DictReader(io.StringIO(z.read(names[0]).decode('utf-8-sig'))))
    if len(rows)!=10000 or [int(r['UDI']) for r in rows]!=list(range(1,10001)):
        raise ValueError('Unexpected original file order or row count')
    if any(r['Type'] not in ('H','L','M') or r['Machine failure'] not in ('0','1') for r in rows):raise ValueError('Unexpected category or target')
    x=np.asarray([[int(r['Type']==t) for t in ('H','L','M')]+[float(r[f]) for f in NUMERIC] for r in rows])
    y=np.asarray([int(r['Machine failure']) for r in rows])
    if not np.isfinite(x).all():raise ValueError('Missing or nonfinite feature; no silent imputation')
    return rows,x,y,sha


def evaluate(archive):
    rows,x,y,sha=load_data(archive)
    partitions={'train':(0,6000),'validation':(6000,8000),'test':(8000,10000)}
    model=DecisionTreeClassifier(**MODEL_CONFIG).fit(x[:6000],y[:6000])
    validation=model.predict_proba(x[6000:8000])[:,1]
    threshold,curve=select_threshold(y[6000:8000],validation)
    scores=model.predict_proba(x[8000:])[:,1]
    test=metrics(y[8000:],scores,threshold)
    baseline=metrics(y[8000:],np.zeros(2000),1)
    examples=[];predictions=[]
    for name, probabilities, start in [('validation',validation,6000),('test',scores,8000)]:
        for offset,score in enumerate(probabilities):
            i=start+offset;actual=int(y[i]);predicted=int(score>=threshold)
            result='tp' if actual and predicted else 'fn' if actual else 'fp' if predicted else 'tn'
            predictions.append(dict(partition=name,udi=int(rows[i]['UDI']),actual=actual,score=float(score),threshold=threshold,predicted=predicted,result=result))
            if name=='test' and result in ('fn','fp') and sum(e['result']==result for e in examples)<8:
                examples.append(dict(udi=int(rows[i]['UDI']),result=result,actual=actual,score=float(score),values=[rows[i]['Type'],*[rows[i][f] for f in NUMERIC]]))
    report=dict(schema_version=1,id='ai4i-tree-v1',title='公开数据预测维护基线',
        source=dict(id='ai4i',sha256=sha,rows=len(rows),failures=int(y.sum()),url='https://archive.ics.uci.edu/dataset/601/ai4i+2020+predictive+maintenance+dataset',license='CC BY 4.0',attribution='AI4I 2020 Predictive Maintenance Dataset (2020), UCI, DOI 10.24432/C5HS5C'),
        implementation=dict(python=platform.python_version(),numpy=np.__version__,sklearn=sklearn.__version__,script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),
        model=dict(name='浅层决策树',config=MODEL_CONFIG,features=FEATURE_FIELDS,feature_names=FEATURE_NAMES,excluded=['UDI','Product ID','Machine failure','TWF','HDF','PWF','OSF','RNF'],score_meaning='类别加权后的树叶评分，未经校准，不是现场故障概率'),
        partitions={name:dict(start_udi=a+1,end_udi=b,rows=b-a,positives=int(y[a:b].sum()),ids_sha256=hashlib.sha256(','.join(str(i) for i in range(a+1,b+1)).encode()).hexdigest()) for name,(a,b) in partitions.items()},
        split_basis='按原文件顺序保留60%训练、20%验证、20%留出测试；原文件顺序不是已核实的现场时间序列，未按真实设备分组。',
        threshold_selection='仅在验证集0.05至0.95步长0.05中最大化F2；同分优先较少误报、再优先较高阈值。F2更重视召回率，但不代表现场成本最优。',
        threshold=threshold,validation_curve=curve,test=test,baseline=baseline,error_examples=examples,
        feature_importance=[dict(name=n,value=float(v)) for n,v in zip(FEATURE_NAMES,model.feature_importances_)],
        boundaries=['公开合成数据实验，不是本厂设备表现。','当前行特征判断当前行标签，未验证提前预警时长或剩余寿命。','留出测试只评价冻结模型与阈值，不参与调参。','未进行跨设备、跨工况外部验证，不能直接用于本厂故障判定。'],
        links=dict(predictions='/knowledge/maintenance-predictions.csv',report='/knowledge/maintenance-benchmark.json',script='/knowledge/evaluate_public_maintenance.py'))
    return report,predictions


def write_outputs(output, archive=None):
    report,predictions=evaluate(archive or ROOT/'frontend/public/knowledge/ai4i.zip');output=Path(output);output.mkdir(parents=True,exist_ok=True)
    (output/'maintenance-benchmark.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    with (output/'maintenance-predictions.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(predictions[0]));writer.writeheader();writer.writerows(predictions)
    (output/'evaluate_public_maintenance.py').write_bytes(Path(__file__).read_bytes())
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,default=ROOT/'frontend/public/knowledge/ai4i.zip')
    parser.add_argument('--output',type=Path,default=ROOT/'frontend/public/knowledge')
    args=parser.parse_args()
    report=write_outputs(args.output,args.archive)
    print(json.dumps({k:report[k] for k in ('threshold','test','baseline')},ensure_ascii=False))
