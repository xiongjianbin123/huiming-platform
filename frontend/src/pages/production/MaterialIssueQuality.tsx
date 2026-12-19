import { Alert, Tag } from 'antd'
import { Link } from 'react-router-dom'
import './MaterialIssueQuality.css'

type Hold = { id: number; lot_id: number; supplier_lot: string; title: string; status: string; revision: number; owner: string; source: string; source_id: number; association: string; history_readable: boolean; closed_at: string | null }
export type QualityCheck = { readable: boolean; fingerprint: string; checked_at: string; basis: string; problems: string[]; positions: { inventory_id: number; inventory_label?: string; status: string; reasons: string[]; lot_count: number; holds: Hold[] }[] }
const labels: Record<string, string> = { blocked: '未关闭隔离', scope_unconfirmed: '来源范围待核实', unavailable: '登记未能读取', not_registered: '未登记来源批次', no_open_hold: '已查平台登记' }
const holdLabels: Record<string, string> = { open: '待调查', investigating: '调查中', submitted: '待核验', closed: '已解除平台隔离' }
const color = (status: string) => ['blocked', 'scope_unconfirmed'].includes(status) ? 'warning' : status === 'unavailable' ? 'error' : 'default'

export default function MaterialIssueQuality({ value, frozen = false, selectedIds = [], operation = '发料', compact = false }: { value: QualityCheck | null | undefined; frozen?: boolean; selectedIds?: number[]; operation?: '发料' | '出库' | '库存更正'|'冻结处置'; compact?: boolean }) {
  const holds = new Map<number, Hold>()
  value?.positions.forEach(position => position.holds.forEach(hold => holds.set(hold.id, hold)))
  const affected = value?.positions.filter(p => ['blocked', 'scope_unconfirmed', 'unavailable'].includes(p.status)).length ?? 0
  return <section className="issue-quality" aria-label={frozen ? `${operation}时隔离登记快照` : '物料隔离联查'}>
    <header><div><span>{operation==='发料'?'质量与领料':operation==='出库'?'质量与出库':operation==='冻结处置'?'质量与冻结处置':'质量与库存更正'}</span><h3>{frozen ? `${operation}时隔离登记快照` : '物料隔离联查'}</h3></div><Link to="/manufacturing?section=holds" target="_blank" rel="noopener noreferrer">打开物料隔离</Link></header>
    {!value ? <Alert type="info" title={frozen ? '原回执未保存隔离登记快照' : '隔离联查尚未读取'} description={frozen ? '保留原回执；未使用当前状态补写历史。' : `请重新核对，未继续${operation}。`} /> : <>
      <p className="issue-quality-summary">{value.readable ? `${value.positions.length} 处ERP库存已联查${affected ? ` · ${affected} 处需处置或核实` : ''}` : `隔离登记暂不可核对，不能继续${operation}`}<small>{new Date(value.checked_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })}（北京时间）{frozen ? ` · 原${operation}时依据` : ''}</small></p>
      {value.problems.length > 0 && <Alert type="error" title="原隔离依据需核查" description={value.problems.join('；')} />}
      {frozen && selectedIds.length > 0 && <p className="issue-quality-basis">本次{operation}位置：{selectedIds.map(id => `库存 #${id}`).join('、')}。其余位置按原隔离状态保留。</p>}
      <details className="issue-quality-evidence" open={!frozen&&(!compact||affected>0)}><summary>查看批次、隔离范围与原依据</summary>
      <div className="issue-quality-positions">{value.positions.map(position => <div key={position.inventory_id}><span>{position.inventory_label || `库存 #${position.inventory_id}`}</span><Tag color={color(position.status)}>{labels[position.status] || '待核实'}</Tag><small>库存 #{position.inventory_id} · {position.lot_count} 个ERP来源批次</small></div>)}</div>
      {!!holds.size && <details className="issue-quality-holds" open={affected > 0}><summary>关联隔离单（{holds.size}）</summary>{[...holds.values()].map(hold => <article key={hold.id}><div><Link to={`/manufacturing?section=holds&hold=${hold.id}`} target="_blank" rel="noopener noreferrer">#{hold.id} {hold.title}</Link><Tag color={hold.status === 'closed' && hold.history_readable ? 'default' : 'warning'}>{hold.history_readable ? holdLabels[hold.status] || '状态待核实' : '处置历史待核实'}</Tag></div><p>来料批次 {hold.supplier_lot} · 原登记负责人 {hold.owner}</p><small>{hold.association === 'exact_erp' ? `原ERP库存 #${hold.source_id}` : `${hold.source.toUpperCase()} 来源 #${hold.source_id} · 仅料号候选关联`}</small><Link to={`/manufacturing?section=materials&lot=${hold.lot_id}`} target="_blank" rel="noopener noreferrer">查看批次来源</Link></article>)}</details>}
      <p className="issue-quality-basis">{value.basis}</p>
      </details>
    </>}
  </section>
}
