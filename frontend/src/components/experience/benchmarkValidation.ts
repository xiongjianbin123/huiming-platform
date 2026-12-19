export type Evaluation = { tp:number; fn:number; fp:number; tn:number; total:number; positives:number; precision:number|null; recall:number|null; accuracy:number; f2:number|null; false_alarm_rate:number|null; alerted:number }
export type ThresholdEvaluation = Evaluation & {threshold:number}
export type Benchmark = {
 schema_version:number;id:string;source:{sha256:string;rows:number;failures:number;license:string;attribution:string};
 implementation:{python:string;numpy:string;sklearn:string;script_sha256:string};
 model:{name:string;features:string[];excluded:string[];score_meaning:string;config:Record<string,unknown>};
 partitions:Record<'train'|'validation'|'test',{start_udi:number;end_udi:number;rows:number;positives:number;ids_sha256:string}>;
 split_basis:string;threshold_selection:string;threshold:number;validation_curve:ThresholdEvaluation[];test:Evaluation;baseline:Evaluation;
 error_examples:{udi:number;result:'fn'|'fp';actual:number;score:number;values:string[]}[];
 boundaries:string[];
}
const object=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v)
const count=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0
const probability=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=1
const strings=(v:unknown):v is string[]=>Array.isArray(v)&&v.every(x=>typeof x==='string')
const sha=(v:unknown)=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v)
export function consistentEvaluation(v:unknown):v is Evaluation {
 if(!object(v)||!['tp','fn','fp','tn','total','positives','alerted'].every(k=>count(v[k])))return false
 const {tp,fn,fp,tn,total,positives,alerted}=v as Evaluation
 if(total===0||tp+fn+fp+tn!==total||tp+fn!==positives||tp+fp!==alerted)return false
 const ratio=(a:number,b:number)=>b?a/b:null
 const expected={precision:ratio(tp,tp+fp),recall:ratio(tp,tp+fn),accuracy:(tp+tn)/total,f2:ratio(5*tp,5*tp+4*fn+fp),false_alarm_rate:ratio(fp,fp+tn)}
 return Object.entries(expected).every(([k,n])=>n===null?v[k]===null:probability(v[k])&&Math.abs(v[k]-n)<1e-10)
}
export function validateBenchmark(value:unknown):Benchmark {
 if(!object(value)||value.schema_version!==1||value.id!=='ai4i-tree-v1'||!object(value.source)||value.source.sha256!=='f601f14294bcf190f9d720676b7f0aea46a26cde9ab8ebc7b4f8174d9d26b252'||value.source.rows!==10000||value.source.failures!==339||typeof value.source.attribution!=='string'||value.source.license!=='CC BY 4.0')throw new Error('来源待核查')
 if(!object(value.implementation)||!['python','numpy','sklearn'].every(k=>typeof (value.implementation as Record<string,unknown>)[k]==='string')||!sha(value.implementation.script_sha256))throw new Error('版本待核查')
 if(!object(value.model)||typeof value.model.name!=='string'||typeof value.model.score_meaning!=='string'||!strings(value.model.features)||!strings(value.model.excluded)||!object(value.model.config))throw new Error('模型依据待核查')
 if(JSON.stringify(value.model.features)!==JSON.stringify(['Type','Air temperature [K]','Process temperature [K]','Rotational speed [rpm]','Torque [Nm]','Tool wear [min]'])||value.model.config.max_depth!==4||value.model.config.min_samples_leaf!==25||value.model.config.class_weight!=='balanced')throw new Error('输入或模型规格待核查')
 if(!object(value.partitions))throw new Error('数据划分待核查')
 let next=1,positives=0
 for(const name of ['train','validation','test']){
  const p=value.partitions[name]
  if(!object(p)||!count(p.start_udi)||!count(p.end_udi)||!count(p.rows)||!count(p.positives)||p.positives>p.rows||p.start_udi!==next||p.end_udi-p.start_udi+1!==p.rows||!sha(p.ids_sha256))throw new Error('数据范围不一致')
  next=p.end_udi+1;positives+=p.positives
 }
 if(next!==10001||positives!==339||!probability(value.threshold)||!Array.isArray(value.validation_curve)||value.validation_curve.length!==19||!consistentEvaluation(value.test)||!consistentEvaluation(value.baseline))throw new Error('评价依据待核查')
 const partitions=value.partitions as Benchmark['partitions']
 const curve=value.validation_curve as ThresholdEvaluation[]
 const threshold=value.threshold
 if(!curve.every((r,i)=>object(r)&&'threshold' in r&&consistentEvaluation(r)&&r.threshold===(i+1)*5/100&&r.total===partitions.validation.rows&&r.positives===partitions.validation.positives))throw new Error('验证曲线不一致')
 for(const r of [value.test,value.baseline])if(r.total!==partitions.test.rows||r.positives!==partitions.test.positives)throw new Error('测试范围不一致')
 const best=[...curve].sort((a,b)=>(b.f2||0)-(a.f2||0)||a.fp-b.fp||b.threshold-a.threshold)[0]
 if(best.threshold!==value.threshold||value.baseline.alerted!==0)throw new Error('冻结阈值或基线不一致')
 if(!['split_basis','threshold_selection'].every(k=>typeof value[k]==='string')||!strings(value.boundaries)||!Array.isArray(value.error_examples))throw new Error('说明待核查')
 if(!value.error_examples.every(e=>object(e)&&count(e.udi)&&e.udi>=partitions.test.start_udi&&e.udi<=partitions.test.end_udi&&probability(e.score)&&strings(e.values)&&e.values.length===6&&((e.result==='fn'&&e.actual===1&&e.score<threshold)||(e.result==='fp'&&e.actual===0&&e.score>=threshold))))throw new Error('样本依据不一致')
 return value as Benchmark
}
