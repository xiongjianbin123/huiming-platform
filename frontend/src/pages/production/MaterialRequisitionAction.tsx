import { useEffect, useState } from 'react'
import { Alert, Button, Descriptions, Form, Input, Modal, Spin } from 'antd'
import client from '../../api/client'
import { scaledAmount, issueError } from './issueAmounts'
type Action = 'create' | 'edit' | 'audit' | 'un_audit' | 'void'
type Row = Record<string, string | number | null>
type Preview = { requisition: Row; requisition_fingerprint: string }
const labels: Record<Action, string> = { create: '建立领料草稿', edit: '修改领料草稿', audit: '核对并审核原单', un_audit: '撤回原单审核', void: '作废原单并保留历史' }
const fields = ['领料单号', '生产订单号', '物料编码', '物料名称', '领料数量', '实领数量', '仓库', '备注']
export default function MaterialRequisitionAction({ action, id, onClose, onDone }: { action: Action; id?: number; onClose: () => void; onDone: () => void }) {
  const [form] = Form.useForm<Record<string, string>>()
  const [preview, setPreview] = useState<Preview | null>(null)
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [stale, setStale] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const editable = action === 'create' || action === 'edit'
  useEffect(() => {
    if (action === 'create') return
    const controller = new AbortController()
    client.get<Preview>(`/api/material-requisitions/${id}/issue-preview`, { signal: controller.signal, timeout: 15000, quietConnectionErrors: true })
      .then(response => {
        if (controller.signal.aborted) return
        setPreview(response.data)
        const values = Object.fromEntries(fields.map(key => [key, String(response.data.requisition[key] ?? '')]))
        form.setFieldsValue(values)
      }).catch(error => { if (!controller.signal.aborted) setError(issueError(error.response?.data?.detail, '原单暂时无法读取，请重新读取')) })
    return () => controller.abort()
  }, [action, id, form, attempt])
  const refresh = () => { setPreview(null); setError(''); setStale(false); setAttempt(v => v + 1) }
  const submit = async () => {
    if (pending || stale) return
    const values = editable ? await form.validateFields().catch(() => null) : {}
    if (values === null) return
    setPending(true); setError('')
    try {
      if (editable) {
        const body = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value === '' ? null : value]))
        if (action === 'create') await client.post('/api/material-requisitions/', body)
        else await client.put(`/api/material-requisitions/${id}`, { ...body, expected_fingerprint: preview!.requisition_fingerprint })
      } else {
        const body = { expected_fingerprint: preview!.requisition_fingerprint }
        if (action === 'void') await client.delete(`/api/material-requisitions/${id}`, { data: body })
        else await client.post(`/api/material-requisitions/${id}/${action === 'un_audit' ? 'un-audit' : 'audit'}`, body)
      }
      onDone(); onClose()
    } catch (error: unknown) {
      const value = error as { response?: { status?: number; data?: { detail?: unknown } } }
      setStale(true)
      setError(issueError(value.response?.data?.detail, '提交结果未确认，请先查询原单；没有自动重复操作'))
    } finally { setPending(false) }
  }
  return <Modal open title={labels[action]} width={620} footer={null} onCancel={onClose} closable={!pending} keyboard={!pending} maskClosable={false}>
    {error && <Alert type="error" title="原单需核对" description={error} style={{ marginBottom: 18 }} />}
    {action !== 'create' && !preview && !error ? <div style={{ textAlign: 'center', padding: 40 }}><Spin /></div> : <>
      {editable ? <Form form={form} layout="vertical" onFinish={submit}><div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(210px,1fr))', gap: '0 16px' }}>{fields.map(name => <Form.Item key={name} name={name} label={name} rules={[{ required: name === '领料单号', message: '请填写领料单号' }, ...(name.includes('数量') ? [{ validator: (_: unknown, value: string) => !value || scaledAmount(value) !== null ? Promise.resolve() : Promise.reject(new Error('请填写非负数，最多4位小数')) }] : [])]}>{name === '备注' ? <Input.TextArea rows={3} /> : <Input inputMode={name.includes('数量') ? 'decimal' : 'text'} />}</Form.Item>)}</div><p style={{ fontSize: 12, color: '#647667' }}>实领数量留空时，确认发料采用领料数量；填写0不会自动替换为领料数量。新单不会自动生成业务编号。</p><Button htmlType="submit" type="primary" loading={pending} disabled={stale || action !== 'create' && !preview}>保存草稿</Button></Form> : preview && <>
        <Descriptions column={1} size="small" items={['领料单号', '生产订单号', '物料编码', '物料名称', '领料数量', '实领数量', '仓库', '单据状态'].map(key => ({ key, label: key, children: String(preview.requisition[key] ?? '未登记') }))} />
        <p style={{ fontSize: 12, color: '#647667', lineHeight: 1.8 }}>{action === 'audit' ? '审核确认当前ERP原单；并未核验正式BOM或独立人员审批。审核后修改数量、仓库等字段需先撤回审核。' : action === 'void' ? '原单将保留为已作废，数量、备注和操作历史保留；不会删除数据或回滚已领库存。' : '撤回后恢复草稿并保留本次记录；不改变库存。'}</p><Button type={action === 'void' ? 'default' : 'primary'} danger={action === 'void'} onClick={submit} loading={pending} disabled={stale}>确认{action === 'audit' ? '审核' : action === 'void' ? '作废' : '撤回审核'}</Button>
      </>}
      {stale && action !== 'create' && <Button onClick={refresh} style={{ marginLeft: 10 }}>重新读取原单</Button>}
    </>}
  </Modal>
}
