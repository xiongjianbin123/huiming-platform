import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { materialRequisitionApi } from '../../api/modules'
import { useState } from 'react'
import { Button, Space } from 'antd'
import MaterialIssueModal from './MaterialIssueModal'
import MaterialRequisitionAction from './MaterialRequisitionAction'
import MaterialReturnModal from './MaterialReturnModal'

const columns = [
  { title: '领料单号', dataIndex: '领料单号', width: 150, fixed: 'left' as const, render: (value: string | null, row: Record<string, unknown>) => value || <span style={{ color: '#647667' }}>原记录 #{String(row.id)}</span> },
  { title: '生产订单号', dataIndex: '生产订单号', width: 150 },
  { title: '物料编码', dataIndex: '物料编码', width: 120 },
  { title: '物料名称', dataIndex: '物料名称', width: 220, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 180, ellipsis: true },
  { title: '领料数量', dataIndex: '领料数量', width: 100, align: 'right' as const },
  { title: '实领数量', dataIndex: '实领数量', width: 100, align: 'right' as const },
  { title: '仓库', dataIndex: '仓库', width: 120 },
  { title: '状态', dataIndex: '单据状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
  { title: '创建日期', dataIndex: '创建日期', width: 110 },
]

export default function MaterialRequisitionList() {
  const [issue, setIssue] = useState<{ id: number; reload: () => void } | null>(null)
  const [returned, setReturned] = useState<{id:number;reload:()=>void}|null>(null)
  const [action, setAction] = useState<{ kind: 'create' | 'edit' | 'audit' | 'un_audit' | 'void'; id?: number; reload: () => void } | null>(null)
  const [revision, setRevision] = useState(0)
  const buttons = (row: Record<string, unknown>, reload: () => void) => <Space wrap size={0}>
    <Button type="link" size="small" onClick={() => setIssue({ id: row.id as number, reload })}>{row.单据状态 === '已审核' ? '核对发料' : '记录 / 回执'}</Button>
    {row.单据状态 === '已领料' && <Button type="link" size="small" onClick={()=>setReturned({id:row.id as number,reload})}>退料 / 回执</Button>}
    {row.单据状态 === '草稿' && <><Button type="link" size="small" onClick={() => setAction({ kind: 'edit', id: row.id as number, reload })}>修改</Button><Button type="link" size="small" onClick={() => setAction({ kind: 'audit', id: row.id as number, reload })}>审核</Button><Button type="link" size="small" danger onClick={() => setAction({ kind: 'void', id: row.id as number, reload })}>作废</Button></>}
    {row.单据状态 === '已审核' && <Button type="link" size="small" onClick={() => setAction({ kind: 'un_audit', id: row.id as number, reload })}>撤回审核</Button>}
  </Space>
  return (
    <>
    <ListPage
      key={revision}
      title="生产领料单"
      breadcrumb={['生产管理', '生产领料单']}
      api={materialRequisitionApi}
      columns={columns}
      statusOptions={['草稿', '已审核', '已领料', '已作废']}
      actionButtons={buttons}
      onNew={() => setAction({ kind: 'create', reload: () => setRevision(v => v + 1) })}
    />
    {issue && <MaterialIssueModal key={issue.id} id={issue.id} onClose={() => setIssue(null)} onDone={issue.reload} />}
    {returned && <MaterialReturnModal key={returned.id} id={returned.id} onClose={()=>setReturned(null)} onDone={returned.reload}/>}
    {action && <MaterialRequisitionAction key={`${action.kind}:${action.id ?? 'new'}`} action={action.kind} id={action.id} onClose={() => setAction(null)} onDone={action.reload} />}
    </>
  )
}
