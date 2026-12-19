import {useState} from 'react'
import {Link} from 'react-router-dom'
import './ErpFlowBoard.css'
const stages=[['预测单','需求预测','/forecast'],['采购申请单','采购申请','/purchase/requests'],['采购入库单','采购入库','/purchase/receipts'],['生产订单','生产执行','/production/orders'],['生产领料单','生产领料','/production/requisitions'],['成品入库单','成品入库','/inventory/finished-receipts'],['出库单','交付出库','/inventory/dispatches']]
export default function ErpFlowBoard({flow}:{flow:Record<string,Record<string,number>>}) {
  const [selected,setSelected]=useState('生产订单')
  const stage=stages.find(s=>s[0]===selected)!,source=flow[selected]
  const valid=source&&Object.values(source).every(n=>Number.isSafeInteger(n)&&n>=0)
  const counts=valid?Object.entries(source):[],total=valid?counts.reduce((n,[,v])=>n+v,0):null
  return <section className="hm-erp-flow" aria-label="经营业务链"><header><div><h2>从需求，到交付。</h2><p>沿单据类型查看当前状态，进入对应工作台处理。</p></div><Link to="/manufacturing?section=orders">查看制造执行</Link></header>
    <nav aria-label="选择业务环节">{stages.map(([id,name])=>{const values=flow[id];const count=values&&Object.values(values).every(v=>Number.isSafeInteger(v)&&v>=0)?Object.values(values).reduce((n,v)=>n+v,0):null;return <button key={id} aria-pressed={selected===id} onClick={()=>setSelected(id)}><span>{name}</span><strong>{count??'—'}<small>单</small></strong><span>{id}</span></button>})}</nav>
    <div className="hm-erp-flow-detail"><div><span>当前选择</span><h3>{stage[0]}</h3><Link to={stage[2]}>打开{stage[1]}工作台</Link></div><div className="hm-erp-flow-status" aria-live="polite">{total===null?<p>此类单据的状态数量待核查，请重新读取经营数据。</p>:total===0?<p>当前没有此类单据，进入工作台查看或登记实际业务。</p>:counts.map(([name,value])=><div key={name}><span>{name}</span><i aria-hidden="true"><b style={{width:`${value/total*100}%`}}/></i><strong>{value}<small>单</small></strong></div>)}</div></div>
    <footer>各环节按本类单据独立统计，数量不表示相互转化率或已建立逐单关联。</footer>
  </section>
}
