import { useEffect, useState } from 'react'
import { DatabaseOutlined, SafetyCertificateOutlined, HistoryOutlined } from '@ant-design/icons'
import { manufacturingApi } from '../../api/manufacturing'
import type { RecoveryStatus } from '../../api/manufacturing'
import { getUser } from '../../api/wmsAuthStorage'
import './RecoveryWorkbench.css'
import LocalServicesPanel from './LocalServicesPanel'

const names: Record<string, string> = { erp: 'ERP 业务', wms: 'WMS 仓储', manufacturing: '制造追溯' }
const tables: Record<string, string> = { wms_stocktake_sessions: '盘点会话', wms_warehouses: '仓库', wms_products: '物料', wms_users: '用户', wms_inbound_orders: '入库单', wms_outbound_orders: '出库单' }
const labels: Record<string, string> = { verified: '校验通过', verified_with_warnings: '备份完整 · 数据待核查', invalid: '校验失败' }
const date = (value?: string) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '尚无记录'
export default function RecoveryWorkbench() {
  const admin = !!getUser()?.isAdmin
  const [page, setPage] = useState(1)
  const [refresh, setRefresh] = useState(0)
  const [selected, setSelected] = useState('')
  const [view, setView] = useState<{page:number; refresh:number; data:RecoveryStatus|null; error:string}|null>(null)
  const current = view?.page === page && view.refresh === refresh ? view : null
  const data = current?.data || null
  const error = current?.error || ''
  useEffect(() => {
    if (!admin) return
    let active = true, sequence = 0, pending = false, known = false
    let observedBundle: string | null | undefined
    const fail = (message:string) => { known=false; setView({page,refresh,data:null,error:message}) }
    const fullRead = async () => {
      const r = await manufacturingApi.recovery(page)
      if (r.data.page !== page) throw new Error('archive scope changed')
      return r.data
    }
    const read = async (scheduleOnly=false) => {
      if (pending) return
      pending = true
      const mine = ++sequence
      try {
        let report: RecoveryStatus | null = null
        if (scheduleOnly) {
          const r = await manufacturingApi.recoverySchedule()
          if (!active || mine !== sequence) return
          if (known && observedBundle === r.data.last_bundle_id) {
            setView(value => value?.page === page && value.refresh === refresh && value.data ? {...value,data:{...value.data,schedule:r.data,scheduled:r.data.running}} : value)
            return
          }
          report = await fullRead()
        } else report = await fullRead()
        if (!active || mine !== sequence) return
        observedBundle = report.schedule.last_bundle_id
        known = true
        setView({page,refresh,data:report,error:''})
      } catch {
        if (active && mine === sequence) fail('备份记录或运行状态暂时无法检查，旧结果已隐藏，请重新校验。')
      } finally { if (mine === sequence) pending=false }
    }
    void read()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void read(true)
    }, 15000)
    return () => { active=false; ++sequence; window.clearInterval(timer) }
  }, [admin, refresh, page])
  const reload = () => setRefresh(v => v + 1)
  if (!admin) return <div className="mf-reference-note"><strong>运行保障目前由管理员查看</strong><p>备份包含内部业务数据，请由本地维护人员管理。</p></div>
  const latest = data?.latest_backup
  const backup = data?.backups.find(b => b.id === selected) || data?.backups[0]
  const pages = Math.max(1, Math.ceil((data?.total || 0) / (data?.page_size || 10)))
  const overdue = latest?.created_at && data && Date.parse(data.schedule.observed_at || data.checked_at) - Date.parse(latest.created_at) > data.freshness_hours * 3600000
  return <div className="mf-recovery">
    <LocalServicesPanel/>
    <div className="mf-recovery-tools"><p>{data ? '本次核对 ' + date(data.checked_at) : error ? '当前校验未完成' : '正在读取本地备份记录…'}</p><button className="mf-text" disabled={!data && !error} onClick={reload}>重新校验备份</button></div>
    {error && <div role="alert" className="mf-error">{error} <button onClick={reload}>重试</button></div>}
    {!data && !error && <p role="status">正在核对文件指纹和数据库内容…</p>}
    {data && <>
      <div className="mf-recovery-metrics">
        <article><DatabaseOutlined /><small>最近数据备份</small><strong>{date(latest?.created_at)}</strong><span className={overdue || latest?.status === 'invalid' ? 'mf-source-warning' : ''}>{!latest ? '尚未建立备份' : overdue ? '已超过24小时提醒线' : labels[latest.status]}</span></article>
        <article><SafetyCertificateOutlined /><small>最近备份恢复演练</small><strong>{date(latest?.drills?.[0]?.verified_at)}</strong><span>{latest?.drills?.length ? '独立副本校验一致' : '本备份尚无恢复演练'}</span></article>
        <article><HistoryOutlined /><small>保留与执行方式</small><strong>{data.scheduled?'本地自动备份':'本地维护'} · 全部保留</strong><span>{data.scheduled ? '后台任务运行中' : data.schedule.reason}</span></article>
      </div>
      <section className="mf-panel mf-backup-schedule" aria-label="自动备份运行状态"><header><h2>每日数据保护</h2><span className={'mf-badge '+(data.schedule.error?'warning':'neutral')}>{({waiting:'等待下一次执行',running:'正在备份与校验',failed:'执行未完成',disabled:'未启用',stopped:'任务未运行'} as Record<string,string>)[data.schedule.phase]||'待核查'}</span></header><div><dl><div><dt>备份周期</dt><dd>{data.schedule.interval_seconds?data.schedule.interval_seconds/3600+' 小时':'尚未配置'}</dd></div><div><dt>下次执行 / 重试</dt><dd>{date(data.schedule.next_due_at||undefined)}</dd></div><div><dt>最近开始</dt><dd>{date(data.schedule.last_attempt_at||undefined)}</dd></div><div><dt>最近成功</dt><dd>{date(data.schedule.last_success_at||undefined)}</dd></div></dl>{data.schedule.error&&<p role="alert" className="mf-source-warning">{data.schedule.error}</p>}<p>状态读取于 {date(data.schedule.observed_at)}，页面可见时每15秒更新。</p><p>服务运行期间自动执行；首次运行先等待一分钟。三库同时暂停写入取得一致快照，完整校验后计为成功。历史备份全部保留。</p>{data.schedule.reason&&<p>{data.schedule.reason}</p>}</div></section>
      <nav className="mf-recovery-pagination" aria-label="备份目录分页"><div><strong>备份目录 · 全部 {data.total} 份</strong><span>当前第 {data.page} 页，每页最多 {data.page_size} 份。翻页核对原副本，顶部始终显示最近一次备份。</span></div><form className="mf-recovery-page-controls" onSubmit={event => {
        event.preventDefault()
        const target = Number(new FormData(event.currentTarget).get('page'))
        if (Number.isSafeInteger(target) && target >= 1 && target <= pages) setPage(target)
      }}><button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button><label>第<input key={page} aria-label="备份页码" name="page" type="number" min={1} max={pages} step={1} defaultValue={page} /></label><span> / {pages} 页</span><button type="submit">跳转</button><button type="button" disabled={page >= pages} onClick={() => setPage(page + 1)}>下一页</button></form></nav>
      {!data.total ? <div className="mf-empty"><h3>尚无可检查的数据备份</h3><p>由本地维护工具创建ERP、WMS和制造库的完整备份后，在此核对结果。</p></div> : <div className="mf-recovery-layout">
        <section className="mf-panel mf-recovery-register"><header><h2>本地备份</h2><small>本页 {data.backups.length} 份</small></header>{data.backups.map(b => <button key={b.id} className={backup?.id === b.id ? 'selected' : ''} aria-pressed={backup?.id === b.id} onClick={() => setSelected(b.id)}><strong>{date(b.created_at)}</strong><small>{b.id}</small><span className={'mf-badge ' + (b.status === 'verified' ? 'neutral' : 'warning')}>{labels[b.status]}</span></button>)}</section>
        <section className="mf-panel mf-recovery-detail">{!backup && <div className="mf-empty"><h3>当前页没有备份记录</h3><p>目录可能已变化，请返回第一页重新校验。</p><button onClick={() => setPage(1)}>返回第一页</button></div>}<header><div><h2>数据恢复依据</h2><p className="mf-mono">{backup?.id}</p></div><span className={'mf-badge ' + (backup?.status === 'verified' ? 'neutral' : 'warning')}>{backup ? labels[backup.status] : ''}</span></header>
          <div className="mf-recovery-body">{backup?.status === 'invalid' ? <div className="mf-error" role="alert">{backup.error}</div> : backup && <>
            <dl><div><dt>覆盖范围</dt><dd>ERP / WMS / 制造追溯</dd></div><div><dt>快照方式</dt><dd>同一时段暂停写入并备份</dd></div><div><dt>数据文件</dt><dd>{((backup.bytes || 0) / 1024 / 1024).toFixed(2)} MB</dd></div><div><dt>最近内容核对</dt><dd>{date(backup.checked_at)}</dd></div></dl>
            <div className="mf-recovery-databases">{backup.databases?.map(d => <article key={d.name}><h3>{names[d.name] || d.name}</h3><strong>{d.rows.toLocaleString()} <small>条记录</small></strong><p>{d.tables} 张表 · 文件完整性通过</p><span className={'mf-badge ' + (d.foreign_key_violations ? 'warning' : 'neutral')}>{d.foreign_key_violations ? d.foreign_key_violations + ' 条关联异常待核查' : '外键检查通过'}</span></article>)}</div>
            {!!backup.warnings && <div className="mf-reference-note"><strong>已有业务数据关联异常保留在备份中</strong><p>副本与原记录一致。请核查对应业务记录；备份和恢复演练不会自动修复、删除或放行业务数据。</p></div>}
            {!!backup.warnings && <details className="mf-recovery-findings"><summary>查看备份时的关联异常</summary><ul>{backup.databases?.flatMap(d => (d.foreign_key_findings || []).map((finding,i) => <li key={d.name + i}><strong>{names[d.name]} · {tables[finding.table] || finding.table}{finding.record_id !== null ? ' #' + finding.record_id : ''}</strong><span>关联{tables[finding.referenced_table] || finding.referenced_table}记录缺失</span><small>{finding.columns.join(' / ')}</small></li>))}</ul><p>以上为备份时的检查结果；此处不推断当前业务记录已修复。</p></details>}
            <h3>恢复演练记录 · 最近20项</h3>{backup.drills?.length ? <ol className="mf-recovery-drills">{backup.drills.map((d,i) => <li key={d.verified_at + i}><time>{date(d.verified_at)}</time><div><strong>独立副本恢复一致</strong><p>文件指纹、表结构、所有记录及自增序号已核对。{d.warnings ? '原有 ' + d.warnings + ' 条关联异常保留。' : '外键检查通过。'}</p></div></li>)}</ol> : <p className="mf-muted">尚无恢复演练。文件校验通过仍需验证独立恢复副本。</p>}
            {!!backup.drill_errors && <p className="mf-source-warning">{backup.drill_errors} 条演练凭证不可核验，请由维护人员检查原记录。</p>}
            <details className="mf-recovery-code"><summary>应用版本对应</summary><p>代码提交 {backup.code_revision || '未取得'}</p><p>{backup.dirty_code ? '备份时工作区还有未提交的修改。' : '备份时未记录已跟踪文件的修改。'} 数据备份不包含应用代码或工程原件。</p></details>
          </>}</div>
        </section>
      </div>}
      <div className="mf-reference-note"><strong>本地数据保护</strong><p>备份覆盖三个数据库，存储在当前Mac。恢复演练创建新的独立副本；生产数据切换需要维护人员另行处理。应用代码、工程原件和异地副本需分别保存；Mac关闭期间，本地服务与维护任务无法执行。</p></div>
    </>}
  </div>
}
