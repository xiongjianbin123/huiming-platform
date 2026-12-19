import { Link } from 'react-router-dom'
import type { Insight } from './insightRules'
import './OperationsBrief.css'

export default function OperationsBrief({ items, readAt, onRefresh }: { items: Insight[]; readAt?: string; onRefresh: () => void }) {
  return <section className="hm-brief" aria-label="运营洞察">
    <header><div className="hm-brief-heading"><span className="hm-brief-symbol" aria-hidden="true">✧</span><div><h2>运营洞察</h2><p>先看依据，再推进下一步。</p></div></div><div className="hm-brief-tools"><span>{readAt ? `读取于 ${new Date(readAt).toLocaleTimeString('zh-CN', {hour12:false})}` : '当前读取结果'} · 规则分析</span><button onClick={onRefresh}>重新分析</button></div></header>
    <div className="hm-brief-grid" style={{'--brief-columns': Math.min(items.length, 4)} as React.CSSProperties}>{items.map(item => <article key={item.id} className={`hm-brief-item ${item.tone}`}><div className="hm-brief-title"><h3>{item.title}</h3><span>{item.tone === 'attention' ? '建议关注' : '核查入口'}</span></div><strong className="hm-brief-number">{item.value}<small>{item.unit}</small></strong><p>{item.summary}</p><details><summary>查看判断依据</summary><p>{item.basis}</p></details><Link to={item.href}>{item.action}<span aria-hidden="true">↗</span></Link></article>)}</div>
    <footer>建议按当前记录与明确规则生成。业务决定请在原工作台核对处理。</footer>
  </section>
}
