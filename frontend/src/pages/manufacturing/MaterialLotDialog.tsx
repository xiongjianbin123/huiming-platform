import { useEffect, useRef, useState } from 'react'
import type { MaterialSource } from '../../api/manufacturing'
import { manufacturingApi } from '../../api/manufacturing'
import RecordDialog from './RecordDialog'
import { createLatestReader } from './latestReader'
import type { ReadState } from './latestReader'
import { materialSourceLocation, materialSourceMatches, materialSourceNeedsReload } from './materialSourceSelection'
import type { MaterialSourceTarget } from './materialSourceSelection'
import { quantityText, submissionError, useSubmission } from './recordUtils'
import './MaterialLotDialog.css'

type Directory = Awaited<ReturnType<typeof manufacturingApi.materialSourceDirectory>>['data']

export default function MaterialLotDialog({ onClose, onSaved }: {onClose: () => void; onSaved: (id: number) => void}) {
  const [system, setSystem] = useState<'erp' | 'wms'>('erp')
  const [input, setInput] = useState('')
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const key = JSON.stringify([system, query, offset, refresh])
  const [directoryRead, setDirectoryRead] = useState<{key: string; state: ReadState<Directory>} | null>(null)
  const directory = directoryRead?.key === key && directoryRead.state.status === 'ready' ? directoryRead.state.value : null
  const directoryError = directoryRead?.key === key && directoryRead.state.status === 'error'
  const directoryReader = useRef(createLatestReader<Directory>())
  const detailReader = useRef(createLatestReader<MaterialSource>())
  const [target, setTarget] = useState<MaterialSourceTarget | null>(null)
  const [detail, setDetail] = useState<ReadState<MaterialSource> | null>(null)
  const [needsReload, setNeedsReload] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [unit, setUnit] = useState('')
  const submit = useSubmission()
  const source = detail?.status === 'ready' ? detail.value : null
  const ready = !!directory && materialSourceMatches(target, source) && !needsReload

  useEffect(() => {
    const reader = directoryReader.current
    void reader.read(async () => (await manufacturingApi.materialSourceDirectory(system, query, offset)).data,
      state => setDirectoryRead({key, state}))
    return () => reader.cancel()
  }, [system, query, offset, refresh, key])
  useEffect(() => {
    const reader = detailReader.current
    return () => reader.cancel()
  }, [])

  const changeDirectory = (nextSystem: 'erp' | 'wms', nextQuery: string, nextOffset: number) => {
    detailReader.current.cancel()
    setTarget(null); setDetail(null); setNeedsReload(false); setError('')
    setDirectoryRead(null); setSystem(nextSystem); setQuery(nextQuery); setOffset(nextOffset)
    setRefresh(value => value + 1)
  }
  const readSource = (next: MaterialSourceTarget) => {
    const changed = next.source !== target?.source || next.id !== target?.id
    if (changed) setUnit('')
    setTarget(next); setNeedsReload(false); setError('')
    void detailReader.current.read(async () => {
      const response = (await manufacturingApi.materialSource(next.source, next.id)).data
      if (!materialSourceMatches(next, response)) throw new Error('Source identity mismatch')
      return response
    }, state => {setDetail(state); if (changed && state.status === 'ready') setUnit(state.value.unit || '')})
  }
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!ready || !source || busy) return
    const fields = new FormData(event.currentTarget)
    setError(''); setBusy(true)
    try {
      const response = await manufacturingApi.createLot(submit({source: source.source, source_id: source.id,
        source_fingerprint: source.fingerprint, supplier: String(fields.get('supplier')),
        supplier_lot: String(fields.get('supplier_lot')), unit: String(fields.get('unit')),
        received_quantity: fields.get('quantity') || null, expires_on: fields.get('expires_on') || null,
        evidence: String(fields.get('evidence'))}))
      onSaved(response.data.id)
    } catch (cause) {
      setError(submissionError(cause, '批次保存失败，请重试。'))
      if (materialSourceNeedsReload(cause)) {setNeedsReload(true); setDetail(null)}
    } finally { setBusy(false) }
  }
  return <RecordDialog title="登记物料批次" busy={busy} onClose={onClose} className="mf-material-lot-dialog">
    <form onSubmit={save}>
      {error && <p role="alert" className="mf-source-warning">{error}</p>}
      <fieldset disabled={busy} className="mf-material-source-selector"><legend>选择原系统物料</legend>
        <div className="mf-source-query"><label>来源系统<select value={system} onChange={event => changeDirectory(event.target.value as 'erp' | 'wms', query, 0)}><option value="erp">ERP 库存记录</option><option value="wms">WMS 物料档案</option></select></label>
          <label>物料、型号或库位<input value={input} maxLength={100} onChange={event => setInput(event.target.value)} onKeyDown={event => {if (event.key === 'Enter') {event.preventDefault(); changeDirectory(system, input.trim(), 0)}}} placeholder="编码、名称、仓库或库位" /></label>
          <button type="button" className="mf-text" onClick={() => changeDirectory(system, input.trim(), 0)}>查询物料</button>
        </div>
        <div className="mf-source-page" aria-label="原系统物料目录分页">
          <span aria-live="polite">{directory ? `${system.toUpperCase()} ${directory.total ? offset + 1 : 0}–${offset + directory.items.length} / ${directory.total} 条记录` : directoryError ? '原系统目录待核查' : '正在读取目录…'}</span>
          <div><button type="button" disabled={!directory || offset === 0} onClick={() => changeDirectory(system, query, Math.max(0, offset - 25))}>上一页物料</button><button type="button" disabled={!directory?.has_more} onClick={() => changeDirectory(system, query, offset + 25)}>下一页物料</button></div>
        </div>
        {directoryError && <p role="alert" className="mf-source-warning">原系统物料目录暂不可读取。<button type="button" className="mf-text" onClick={() => changeDirectory(system, query, offset)}>重新读取目录</button></p>}
        {directory && !directory.items.length && <p className="mf-muted">没有匹配的物料记录。调整查询或来源系统；不自动合并不同库位。</p>}
        <div className="mf-source-options" role="group" aria-label="原系统物料记录">
          {directory?.items.map(item => <button type="button" key={`${item.source}:${item.id}`} aria-pressed={target?.source === item.source && target.id === item.id}
            onClick={() => readSource({source: system, id: item.id})}>
            <strong>{item.code || '编码未提供'} <span>{item.name || '名称未提供'}</span></strong>
            <small>{materialSourceLocation(item)}</small><small>{item.model ? `型号 ${item.model} / ` : ''}{item.unit || '单位未提供'} / {item.source.toUpperCase()} #{item.id}</small>
          </button>)}
        </div>
      </fieldset>
      <section className="mf-source-confirmation" aria-label="当前原始物料依据" aria-live="polite">
        {!target && <p>选择一条原始物料记录，核对后登记来料标签。</p>}
        {target && <><header><h3>{target.source.toUpperCase()} 原记录 #{target.id}</h3><button type="button" className="mf-text" disabled={busy} onClick={() => readSource(target)}>重新核对原物料</button></header>
          {detail?.status === 'loading' && <p role="status">正在读取当前原始记录，暂不能保存…</p>}
          {detail?.status === 'error' && <p role="alert" className="mf-source-warning">原始记录暂不可读取，请重新核对；当前不能保存。</p>}
          {source && <><strong>{source.code} / {source.name}</strong><p>{materialSourceLocation(source)}</p><p>原系统数量 {quantityText(source.quantity)} {source.unit}<br /><small>按当前记录读取；本批次数量按实际来料标签另行填写。</small></p></>}
          {needsReload && <p role="alert" className="mf-source-warning">原物料依据需要重新核对。表单内容已保留，核对成功后才能继续保存。</p>}
        </>}
      </section>
      <fieldset disabled={busy} className="mf-material-label-fields"><legend>实际来料标签</legend>
        <div className="mf-form-grid"><label>供应商<input name="supplier" required maxLength={120} /></label><label>供应商批次<input name="supplier_lot" required maxLength={120} /></label>
          <label>实际计量单位<input name="unit" value={unit} onChange={event => setUnit(event.target.value)} required maxLength={20} /></label>
          <label>批次数量（有依据时填写）<input name="quantity" type="number" step="any" min="0.000001" /></label>
        </div>
        <label>有效期结束（有依据时填写）<input name="expires_on" type="date" /></label>
        <label>来料标签与登记依据<textarea name="evidence" rows={3} required minLength={4} maxLength={4000} placeholder="实际供应商标签、送货批次或报告编号" /></label>
      </fieldset>
      <p className="mf-muted">数量和有效期按实际依据填写。ERP/WMS 出入库在原系统办理。</p>
      <button type="submit" className="mf-primary" disabled={busy || !ready}>{busy ? '保存中…' : '保存物料批次'}</button>
    </form>
  </RecordDialog>
}
