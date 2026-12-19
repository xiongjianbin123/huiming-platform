import { useState, useEffect } from 'react'
import { Card, Table, Button, Tag, Space, Typography, message, Modal, Input } from 'antd'
import { CheckOutlined, CloseOutlined } from '@ant-design/icons'
import { wmsOutboundApi } from '../../api/modules'

const { Title, Text } = Typography

interface Product { id: number; barcode?: string; sku: string; name: string; unit: string }
interface Warehouse { id: number; name: string }
interface OrderItem { id: number; quantity: number; serialNo?: string; product: Product; warehouse?: Warehouse }
interface Order {
  id: number; orderNo: string; customer?: string; operator?: string; status: string
  createdAt: string; items?: OrderItem[]; currentApproverName?: string
}

export default function WmsApprovalTasks() {
  const [data, setData] = useState<Order[]>([])
  const [loading, setLoading] = useState(false)
  const [detailOrder, setDetailOrder] = useState<Order | null>(null)
  const [detailVisible, setDetailVisible] = useState(false)

  const fetchData = async () => {
    setLoading(true)
    try {
      const res = await wmsOutboundApi.pendingForMe()
      setData(res.data)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchData() }, [])

  const viewDetail = (row: Order) => {
    setDetailOrder(row)
    setDetailVisible(true)
  }

  const approve = async (order: Order) => {
    try {
      await wmsOutboundApi.approve(order.id)
      message.success('已通过')
      setDetailVisible(false)
      fetchData()
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '操作失败')
    }
  }

  const reject = (order: Order) => {
    let comment = ''
    Modal.confirm({
      title: '驳回出库单',
      content: (
        <div>
          <Text type="secondary">请填写驳回理由（必填）：</Text>
          <Input.TextArea rows={2} style={{ marginTop: 8 }} onChange={e => { comment = e.target.value }} />
        </div>
      ),
      onOk: async () => {
        if (!comment.trim()) { message.error('请填写驳回理由'); return Promise.reject() }
        try {
          await wmsOutboundApi.reject(order.id, comment.trim())
          message.success('已驳回')
          setDetailVisible(false)
          fetchData()
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '操作失败')
        }
      },
    })
  }

  const columns = [
    { title: '出库单号', dataIndex: 'orderNo', width: 160 },
    { title: '客户', dataIndex: 'customer', render: (v: string) => v || '—' },
    { title: '提交人', dataIndex: 'operator', width: 100 },
    { title: '创建时间', dataIndex: 'createdAt', width: 160, render: (v: string) => new Date(v).toLocaleString('zh-CN') },
    { title: '明细数', width: 90, align: 'center' as const, render: (_: unknown, r: Order) => r.items?.length || 0 },
    {
      title: '操作', width: 220, fixed: 'right' as const,
      render: (_: unknown, r: Order) => (
        <Space size={4}>
          <Button size="small" onClick={() => viewDetail(r)}>详情</Button>
          <Button size="small" type="primary" icon={<CheckOutlined />} onClick={() => approve(r)}>通过</Button>
          <Button size="small" danger icon={<CloseOutlined />} onClick={() => reject(r)}>驳回</Button>
        </Space>
      ),
    },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>待我审批</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 待我审批</div>
      </div>

      <Card size="small">
        <Table dataSource={data} columns={columns} rowKey="id" loading={loading}
          size="small" pagination={false}
          locale={{ emptyText: '暂无待审批单据' }} />
      </Card>

      <Modal title="出库单详情" open={detailVisible} onCancel={() => setDetailVisible(false)}
        footer={null} width={700}>
        {detailOrder && (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailOrder.orderNo}</Text></Text>
              <Tag color="processing">待审批</Tag>
              <Text>客户：{detailOrder.customer || '—'}</Text>
              <Text>提交人：{detailOrder.operator || '—'}</Text>
            </Space>
            <Table
              dataSource={detailOrder.items || []}
              columns={[
                { title: '条形码/序列号', width: 200, render: (_: unknown, r: OrderItem) => r.serialNo ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</> : r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '仓库', width: 100, render: (_: unknown, r: OrderItem) => r.warehouse?.name || '—' },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: OrderItem) => `${r.quantity} ${r.product.unit}` },
              ]}
              rowKey="id" size="small" pagination={false}
            />
            <div style={{ marginTop: 16, textAlign: 'right' }}>
              <Space>
                <Button type="primary" icon={<CheckOutlined />} onClick={() => approve(detailOrder)}>通过</Button>
                <Button danger icon={<CloseOutlined />} onClick={() => reject(detailOrder)}>驳回</Button>
              </Space>
            </div>
          </>
        )}
      </Modal>
    </div>
  )
}
