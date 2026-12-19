import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { CalibrationReference, TraceEvent } from '../../api/manufacturing'

export function CalibrationField({ equipmentId, required = false }: { equipmentId: string; required?: boolean }) {
  const [records, setRecords] = useState<CalibrationReference[]>([])
  const [selected, setSelected] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    if (!equipmentId) return
    let current = true
    manufacturingApi.calibrations(equipmentId).then(response => { if (current) setRecords(response.data) }).catch(() => { if (current) setError('校准依据读取失败，请关闭表单后重试。') })
    return () => { current = false }
  }, [equipmentId])
  const certificate = records.find(record => String(record.approval_id) === selected)
  return <fieldset><legend>仪器校准依据</legend><label>关联已核验校准证书<select required={required} name="calibration_approval_id" value={selected} onChange={event => setSelected(event.target.value)}><option value="">暂未关联校准证书</option>{records.map(record => <option key={record.approval_id} value={record.approval_id}>{record.certificate} / {record.valid_from}～{record.valid_until}</option>)}</select></label>{error && <p role="alert" className="mf-source-warning">{error}</p>}{certificate && <p className="mf-muted">证书核验人 {certificate.reviewer} / {new Date(certificate.reviewed_at).toLocaleString('zh-CN')}<br />{certificate.submission_evidence}</p>}<p className="mf-muted">关联时须填写实际检验时间，按北京时间核对证书有效日期。未关联时保留待补依据；校准要求还需按正式检验规范确认。</p></fieldset>
}

export function CalibrationEvidence({ event }: { event: TraceEvent }) {
  const certificate = event.payload.calibration_reference
  if (event.payload.kind !== 'inspection') return null
  if (!certificate) return <p className="mf-source-warning">校准证书未关联；仪器适用性与校准要求待按检验规范核查。</p>
  return <div className="mf-calibration-proof"><strong>校准证书 {certificate.certificate}</strong><small>有效期 {certificate.valid_from}～{certificate.valid_until} / 检验日期 {certificate.inspected_on}（北京时间）</small><small>核验人 {certificate.reviewer} / {new Date(certificate.reviewed_at).toLocaleString('zh-CN')}</small><p>{certificate.submission_evidence}</p><Link to={`/manufacturing?section=care&task=${certificate.task_id}`}>设备校准任务 #{certificate.task_id} / 核验记录 #{certificate.approval_id}</Link>{certificate.review_after_inspection && <p className="mf-source-warning">证书核验晚于检验发生时间，需质量人员核对历史使用依据。</p>}</div>
}
