import { useState, useEffect } from 'react'
import { Table, Tag, Empty, Spin, Modal, Space, Typography, Steps } from 'antd'
import { wmsProductApi, wmsInboundApi, wmsOutboundApi } from '../../api/modules'

const { Text } = Typography

const IN_STATUS_COLOR: Record<string, string> = { draft: 'warning', confirmed: 'success' }
const IN_STATUS_LABEL: Record<string, string> = { draft: '草稿', confirmed: '已确认' }
const OUT_STATUS_COLOR: Record<string, string> = {
  draft: 'default', pending_approval: 'processing', confirmed: 'success', rejected: 'error',
}
const OUT_STATUS_LABEL: Record<string, string> = {
  draft: '草稿', pending_approval: '待审批', confirmed: '已出库', rejected: '已驳回',
}
const APPROVAL_STEP_STATUS: Record<string, 'wait' | 'process' | 'finish' | 'error'> = {
  pending: 'wait', approved: 'finish', rejected: 'error',
}

interface InboundOrderRow {
  orderId: number; orderNo: string; status: string; supplier?: string; operator?: string
  createdAt?: string; statusChangedAt?: string; quantity: number; serialNo?: string; warehouse?: string
}
interface OutboundOrderRow {
  orderId: number; orderNo: string; status: string; customer?: string; operator?: string
  reason?: string; createdAt?: string; statusChangedAt?: string; quantity: number; serialNo?: string; warehouse?: string
}

const fmt = (v?: string) => v ? new Date(v).toLocaleString('zh-CN') : '-'

export default function ProductOrdersPanel({ productId }: { productId: number }) {
  const [loading, setLoading] = useState(true)
  const [inbound, setInbound] = useState<InboundOrderRow[]>([])
  const [outbound, setOutbound] = useState<OutboundOrderRow[]>([])

  const [detailKind, setDetailKind] = useState<'in' | 'out' | null>(null)
  const [detailData, setDetailData] = useState<any>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  useEffect(() => {
    setLoading(true)
    wmsProductApi.orders(productId).then(r => {
      setInbound(r.data.inbound)
      setOutbound(r.data.outbound)
    }).finally(() => setLoading(false))
  }, [productId])

  const openInboundDetail = (orderId: number) => {
    setDetailKind('in')
    setDetailLoading(true)
    wmsInboundApi.get(orderId).then(r => setDetailData(r.data)).finally(() => setDetailLoading(false))
  }
  const openOutboundDetail = (orderId: number) => {
    setDetailKind('out')
    setDetailLoading(true)
    wmsOutboundApi.get(orderId).then(r => setDetailData(r.data)).finally(() => setDetailLoading(false))
  }
  const closeDetail = () => { setDetailKind(null); setDetailData(null) }

  if (loading) return <div style={{ padding: 24, textAlign: 'center' }}><Spin /></div>

  const inboundColumns = [
    { title: '入库单号', dataIndex: 'orderNo', width: 160 },
    { title: '供应商', dataIndex: 'supplier', width: 140, ellipsis: true, render: (v: string) => v || '-' },
    { title: '仓库', dataIndex: 'warehouse', width: 120 },
    { title: '数量', dataIndex: 'quantity', width: 70, align: 'right' as const },
    { title: '资产编号', dataIndex: 'serialNo', width: 140, render: (v: string) => v || '-' },
    {
      title: '状态', dataIndex: 'status', width: 90,
      render: (v: string, r: InboundOrderRow) => (
        <a onClick={() => openInboundDetail(r.orderId)}>
          <Tag color={IN_STATUS_COLOR[v]} style={{ cursor: 'pointer' }}>{IN_STATUS_LABEL[v] || v}</Tag>
        </a>
      ),
    },
    { title: '创建时间', dataIndex: 'createdAt', width: 150, render: fmt },
    { title: '状态变更时间', dataIndex: 'statusChangedAt', width: 150, render: fmt },
  ]

  const outboundColumns = [
    { title: '出库单号', dataIndex: 'orderNo', width: 160 },
    { title: '领用事由', dataIndex: 'reason', width: 160, ellipsis: true, render: (v: string) => v || '-' },
    { title: '客户/领用人', dataIndex: 'customer', width: 120, ellipsis: true, render: (v: string) => v || '-' },
    { title: '仓库', dataIndex: 'warehouse', width: 120 },
    { title: '数量', dataIndex: 'quantity', width: 70, align: 'right' as const },
    { title: '资产编号', dataIndex: 'serialNo', width: 140, render: (v: string) => v || '-' },
    {
      title: '状态', dataIndex: 'status', width: 90,
      render: (v: string, r: OutboundOrderRow) => (
        <a onClick={() => openOutboundDetail(r.orderId)}>
          <Tag color={OUT_STATUS_COLOR[v]} style={{ cursor: 'pointer' }}>{OUT_STATUS_LABEL[v] || v}</Tag>
        </a>
      ),
    },
    { title: '创建时间', dataIndex: 'createdAt', width: 150, render: fmt },
    { title: '状态变更时间', dataIndex: 'statusChangedAt', width: 150, render: fmt },
  ]

  return (
    <div>
      <div style={{ fontWeight: 500, marginBottom: 8 }}>入库记录</div>
      {inbound.length === 0
        ? <Empty description="暂无入库记录" style={{ margin: '12px 0' }} />
        : <Table dataSource={inbound} columns={inboundColumns} rowKey="orderId" size="small" pagination={false} scroll={{ x: 950 }} />}
      <div style={{ fontWeight: 500, margin: '16px 0 8px' }}>出库记录</div>
      {outbound.length === 0
        ? <Empty description="暂无出库记录" style={{ margin: '12px 0' }} />
        : <Table dataSource={outbound} columns={outboundColumns} rowKey="orderId" size="small" pagination={false} scroll={{ x: 1050 }} />}

      <Modal
        title={detailKind === 'in' ? '入库单详情' : '出库单详情'}
        open={!!detailKind} onCancel={closeDetail} footer={null} width={720}
      >
        {detailLoading || !detailData ? (
          <div style={{ padding: 24, textAlign: 'center' }}><Spin /></div>
        ) : detailKind === 'in' ? (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailData.orderNo}</Text></Text>
              <Tag color={IN_STATUS_COLOR[detailData.status]}>{IN_STATUS_LABEL[detailData.status] || detailData.status}</Tag>
              <Text>供应商：{detailData.supplier || '—'}</Text>
              <Text>操作人：{detailData.operator || '—'}</Text>
            </Space>
            <Table
              dataSource={detailData.items || []}
              columns={[
                { title: '条形码/序列号', width: 200, render: (_: unknown, r: any) => r.serialNo || r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '仓库', width: 100, render: (_: unknown, r: any) => r.warehouse?.name || '—' },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: any) => `${r.quantity} ${r.product.unit}` },
              ]}
              rowKey="id" size="small" pagination={false}
            />
          </>
        ) : (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailData.orderNo}</Text></Text>
              <Tag color={OUT_STATUS_COLOR[detailData.status]}>{OUT_STATUS_LABEL[detailData.status] || detailData.status}</Tag>
              <Text>客户：{detailData.customer || '—'}</Text>
              <Text>事由：{detailData.reason || '—'}</Text>
              <Text>操作人：{detailData.operator || '—'}</Text>
              {detailData.status === 'pending_approval' && detailData.currentApproverName && (
                <Text type="warning">等待「{detailData.currentApproverName}」审批</Text>
              )}
            </Space>
            {detailData.approvals && detailData.approvals.length > 0 && (
              <Steps
                size="small"
                style={{ marginBottom: 16 }}
                items={detailData.approvals
                  .filter((a: any) => a.submissionNo === detailData.submissionNo)
                  .map((a: any) => ({
                    title: a.stepLabel,
                    description: a.actorName
                      ? `${a.status === 'rejected' ? '驳回' : '通过'}：${a.actorName}${a.comment ? `（${a.comment}）` : ''}`
                      : a.requiredApproverName,
                    status: APPROVAL_STEP_STATUS[a.status] || 'wait',
                  }))}
              />
            )}
            <Table
              dataSource={detailData.items || []}
              columns={[
                { title: '条形码/序列号', width: 200, render: (_: unknown, r: any) => r.serialNo || r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '仓库', width: 100, render: (_: unknown, r: any) => r.warehouse?.name || '—' },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: any) => `${r.quantity} ${r.product.unit}` },
              ]}
              rowKey="id" size="small" pagination={false}
            />
          </>
        )}
      </Modal>
    </div>
  )
}
