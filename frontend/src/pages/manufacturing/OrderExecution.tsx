import {useEffect, useState} from 'react'
import {Link, useSearchParams} from 'react-router-dom'
import {executionStages, orderExecutionApi} from './orderExecutionApi'
import type {ExecutionStage, OrderExecutionResult} from './orderExecutionApi'
import {submissionError} from './recordUtils'
import './OrderExecution.css'

export default function OrderExecution({orderId, orderFingerprint}: {orderId: number; orderFingerprint: string}) {
  const [params, setParams] = useSearchParams()
  const q = params.get('execution_q') || '', stage = params.get('execution_stage') || ''
  const rawOffset = params.get('execution_offset') || '0', offset = /^\d+$/.test(rawOffset) ? Number(rawOffset) : -1
  const key = JSON.stringify([orderId, q, stage, offset, orderFingerprint])
  const [loaded, setLoaded] = useState<{key: string; data: OrderExecutionResult} | null>(null)
  const [failure, setFailure] = useState<{key: string; text: string} | null>(null)
  const [refresh, setRefresh] = useState(0)
  const data = loaded?.key === key ? loaded.data : null
  const error = failure?.key === key ? failure.text : ''
  const update = (fields: Record<string, string>) => setParams(previous => {
    const next = new URLSearchParams(previous)
    for (const [name, value] of Object.entries(fields)) {if (value) next.set(name, value); else next.delete(name)}
    return next
  })
  const reread = () => {setLoaded(null); setFailure(null); setRefresh(v => v + 1)}
  useEffect(() => {
    if (document.hidden) return
    let current = true
    orderExecutionApi.read(orderId, q, stage, offset).then(r => {
      if (current) {setLoaded({key, data: r.data}); setFailure(null)}
    }).catch(cause => {
      if (current) {setLoaded(null); setFailure({key, text: submissionError(cause, '订单执行记录暂不可读取，请重新读取。')})}
    })
    return () => {current = false}
  }, [orderId, q, stage, offset, key, refresh])
  useEffect(() => {
    const visible = () => {setLoaded(null); setFailure(null); setRefresh(v => v + 1)}
    const timer = window.setInterval(() => {if (!document.hidden) setRefresh(v => v + 1)}, 30000)
    document.addEventListener('visibilitychange', visible); window.addEventListener('focus', visible)
    return () => {clearInterval(timer); document.removeEventListener('visibilitychange', visible); window.removeEventListener('focus', visible)}
  }, [])
  return <section className="oe-workbench" aria-label="订单执行视图">
    <header className="oe-heading"><div><h3>这张订单，当前走到哪里</h3><p>沿每件产品的原工艺、待处理项与放行记录查看。</p><Link to={`/production/orders?journey=${orderId}`}>联查销售、采购、出库与客户签收</Link></div><button onClick={reread}>重新读取执行记录</button></header>
    {error && <p role="alert" className="mf-source-warning">{error}</p>}
    {!data && !error && <p role="status">正在核对订单关联与执行依据…</p>}
    {data && <>
      {data.order_fingerprint !== orderFingerprint && <p className="mf-source-warning">ERP订单已变化，请刷新上方订单详情后核对；以下执行记录来自最新读取。</p>}
      <nav className="oe-stages" aria-label="订单执行阶段">
        <button aria-pressed={!stage} onClick={() => update({execution_stage: '', execution_offset: ''})}><span>关联档案</span><strong>{data.registered_units}</strong></button>
        {Object.entries(executionStages).map(([value, label]) => <button key={value} className={'oe-stage-' + value} aria-pressed={stage === value} onClick={() => update({execution_stage: stage === value ? '' : value, execution_offset: ''})}><span>{label}</span><strong>{data.stage_counts[value as ExecutionStage]}</strong></button>)}
      </nav>
      {data.partial && <p className="mf-source-warning">有 {data.stage_counts.unknown} 份档案的原依据待核查，阶段数量仅表示当前可读取的结果。</p>}
      {!!data.changed_order_links && <p className="oe-note">{data.changed_order_links} 份档案关联时的订单快照与当前ERP记录不同。原关联保留，需核对变更影响。</p>}
      <form className="oe-query" onSubmit={event => {event.preventDefault(); update({execution_q: String(new FormData(event.currentTarget).get('q') || '').trim(), execution_offset: ''})}}>
        <label>查找关联产品<input key={q} name="q" defaultValue={q} maxLength={120} placeholder="序列号、产品型号或批次" /></label><button>查找档案</button>
      </form>
      {!data.registered_units ? <div className="oe-empty"><h4>尚无明确关联的产品档案</h4><p>先核对产品对应关系，再从实际序列号关联这张订单，工序和检验记录会在此汇总。</p><Link to="/manufacturing?section=trace">进入产品追溯</Link></div> : !data.items.length ? <p className="oe-empty">当前条件没有档案，请调整阶段或关键词。</p> :
        <div className="oe-units">{data.items.map(item => <article className="oe-unit" key={item.serial}>
          <header><div><Link className="oe-serial" to={item.trace_href}>{item.serial}</Link><p>{item.product_id || '产品关联待核查'}{item.lot && ` / 批次 ${item.lot}`}</p></div><strong className={'oe-status oe-stage-' + item.stage}>{executionStages[item.stage]}</strong></header>
          {item.problem && <p className="mf-source-warning">{item.problem}</p>}
          {item.order_source_current === false && <p className="oe-note">订单原关联快照已变化，核对原关联 #{item.order_link_id}。</p>}
          {item.route && <div className="oe-route"><Link to={`/manufacturing?section=routes&version=${item.route.version_id}`}>工艺 {item.route.version_label}</Link><span>已记录完成 {item.route.completed_steps} / {item.route.total_steps} 个节点</span><meter min={0} max={item.route.total_steps} value={item.route.completed_steps} aria-label={`${item.serial} 工艺已记录节点`} /></div>}
          {item.next_step && <p className="oe-next">下一节点：<Link to={item.trace_href}>{item.next_step.name}</Link><small>{item.next_step.equipment_ids.map((id, index) => <span key={id}>{index > 0 && ' / '}<Link to={`/manufacturing?section=equipment&equipment=${encodeURIComponent(id)}`}>{id}</Link></span>)}</small></p>}
          {!!item.issues.length && <details className="oe-issues"><summary>{item.issues.length} 类依据需要处理</summary>{item.issues.map(issue => <p key={issue.kind}><Link to={issue.href}>{issue.label}</Link><small>{issue.reason}</small></p>)}</details>}
          <footer><Link to={item.trace_href}>单件原档案</Link><Link to={item.timeline_href}>全过程回放</Link>{item.release_href && <Link to={item.release_href}>{item.release ? '原放行记录' : '放行检查'}</Link>}</footer>
        </article>)}</div>}
      <nav className="oe-pagination" aria-label="订单关联档案分页"><button disabled={offset <= 0} onClick={() => update({execution_offset: String(Math.max(0, offset - 25))})}>上一页档案</button><span>{Math.min(offset + 1, data.total)}–{Math.min(offset + data.items.length, data.total)} / {data.total}</span><button disabled={!data.has_more} onClick={() => update({execution_offset: String(offset + 25)})}>下一页档案</button></nav>
      <details className="oe-basis"><summary>查看统计范围与读取时间</summary><p>{data.basis}</p><p>最近读取：{new Date(data.checked_at).toLocaleString('zh-CN', {hour12: false})}</p></details>
    </>}
  </section>
}
