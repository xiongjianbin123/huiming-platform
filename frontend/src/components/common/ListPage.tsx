import { useState, useEffect, useCallback, useRef } from 'react'
import { Alert, Card, Form, Input, Button, Space, Select, Table, Popconfirm, message } from 'antd'
import type { TableColumnType } from 'antd'
import { PlusOutlined, SearchOutlined, ReloadOutlined } from '@ant-design/icons'
import PageContainer from './PageContainer'

interface ListPageProps {
  title: string
  initialKeyword?: string
  showActions?: boolean
  breadcrumb: string[]
  api: {
    list: (params?: Record<string, unknown>) => Promise<{ data: { items: unknown[]; total: number } }>
    remove?: (id: number) => Promise<unknown>
    audit?: (id: number) => Promise<unknown>
    confirm?: (id: number) => Promise<unknown>
    issue?: (id: number) => Promise<unknown>
  }
  columns: TableColumnType<Record<string, unknown>>[]
  statusField?: string
  statusOptions?: string[]
  extraFilters?: React.ReactNode
  onNew?: () => void
  onView?: (record: Record<string, unknown>) => void
  onEdit?: (record: Record<string, unknown>) => void
  rowKey?: string
  actionButtons?: (record: Record<string, unknown>, reload: () => void) => React.ReactNode
}

export default function ListPage({
  title,
  initialKeyword,
  showActions = true,
  breadcrumb,
  api,
  columns,
  statusField = '单据状态',
  statusOptions = ['草稿', '已审核', '已确认', '已关闭'],
  extraFilters,
  onNew,
  onView,
  onEdit,
  rowKey = 'id',
  actionButtons,
}: ListPageProps) {
  const [data, setData] = useState<Record<string, unknown>[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [readError, setReadError] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [form] = Form.useForm()
  const [extraParams] = useState<Record<string, unknown>>({})
  const latestRead = useRef(0)

  const load = useCallback(async (p = page, ps = pageSize, extra = extraParams) => {
    const generation = ++latestRead.current
    setLoading(true)
    setReadError(false)
    setData([])
    setTotal(0)
    try {
      const fields = form.getFieldsValue()
      const params = { page: p, page_size: ps, ...fields, ...extra }
      const res = await api.list(params)
      if (generation !== latestRead.current) return
      setData(res.data.items as Record<string, unknown>[])
      setTotal(res.data.total)
    } catch {
      if (generation === latestRead.current) setReadError(true)
    } finally {
      if (generation === latestRead.current) setLoading(false)
    }
  }, [page, pageSize, extraParams, form, api])

  useEffect(() => {
    const reads = latestRead
    void load()
    return () => { reads.current++ }
  }, [load])

  const reload = () => load(page, pageSize)

  const handleSearch = () => {
    setPage(1)
    load(1, pageSize)
  }

  const handleReset = () => {
    form.resetFields()
    form.setFieldValue('keyword', undefined)
    setPage(1)
    load(1, pageSize, {})
  }

  const handleDelete = async (id: number) => {
    if (!api.remove) return
    try {
      await api.remove(id)
      message.success('删除成功')
      reload()
    } catch { message.error('删除结果未确认，请重新读取原单') }
  }

  const handleAudit = async (id: number) => {
    if (!api.audit) return
    try {
      await api.audit(id)
      message.success('审核成功')
      reload()
    } catch { message.error('审核结果未确认，请重新读取原单') }
  }

  const handleConfirm = async (id: number) => {
    if (!api.confirm) return
    try {
      await api.confirm(id)
      message.success('确认成功')
      reload()
    } catch { message.error('确认结果未确认，请重新读取原单') }
  }

  const handleIssue = async (id: number) => {
    if (!api.issue) return
    try {
      await api.issue(id)
      message.success('发料成功')
      reload()
    } catch { message.error('发料结果未确认，请重新读取原单与库存') }
  }

  const actionCol: TableColumnType<Record<string, unknown>> = {
    title: '操作',
    key: 'action',
    width: 200,
    fixed: 'right' as const,
    render: (_, record) => {
      if (actionButtons) return actionButtons(record, reload)
      return (
        <Space size={0}>
          {onView && <Button type="link" size="small" onClick={() => onView(record)}>查看</Button>}
          {onEdit && <Button type="link" size="small" onClick={() => onEdit(record)}>编辑</Button>}
          {api.audit && record[statusField] === '草稿' && (
            <Button type="link" size="small" onClick={() => handleAudit(record.id as number)}>审核</Button>
          )}
          {api.confirm && (record[statusField] === '草稿' || record[statusField] === '已审核') && (
            <Popconfirm title="确认入库/出库？此操作将更新库存" onConfirm={() => handleConfirm(record.id as number)}>
              <Button type="link" size="small">确认</Button>
            </Popconfirm>
          )}
          {api.issue && (record[statusField] === '草稿' || record[statusField] === '已审核') && (
            <Popconfirm title="确认发料？此操作将扣减库存" onConfirm={() => handleIssue(record.id as number)}>
              <Button type="link" size="small">发料</Button>
            </Popconfirm>
          )}
          {api.remove && (
            <Popconfirm title="确认删除？" onConfirm={() => handleDelete(record.id as number)}>
              <Button type="link" size="small" danger>删除</Button>
            </Popconfirm>
          )}
        </Space>
      )
    },
  }

  const allColumns = showActions ? [...columns, actionCol] : columns

  return (
    <PageContainer title={title} breadcrumb={breadcrumb}>
      {readError && <Alert type="error" title="当前单据未能读取，旧数据已隐藏。" action={<Button onClick={reload}>重新读取</Button>} style={{ marginBottom: 16 }} />}
      <Card className="hm-filter-card" styles={{ body: { padding: '14px 18px 6px' } }}>
        <Form form={form} initialValues={{ keyword: initialKeyword || undefined }} layout="inline" style={{ flexWrap: 'wrap', gap: 8 }}>
          <Form.Item name="keyword" style={{ marginBottom: 8 }}>
            <Input placeholder="关键字搜索" prefix={<SearchOutlined />} style={{ width: 200 }} allowClear />
          </Form.Item>
          {statusOptions.length > 0 && <Form.Item name={statusField} style={{ marginBottom: 8 }}>
            <Select placeholder="单据状态" allowClear style={{ width: 120 }}>
              {statusOptions.map((s) => <Select.Option key={s} value={s}>{s}</Select.Option>)}
            </Select>
          </Form.Item>}
          {extraFilters}
          <Form.Item style={{ marginBottom: 8 }}>
            <Space>
              <Button type="primary" icon={<SearchOutlined />} onClick={handleSearch}>查询</Button>
              <Button icon={<ReloadOutlined />} onClick={handleReset}>重置</Button>
              {onNew && <Button type="primary" icon={<PlusOutlined />} onClick={onNew}>新建</Button>}
            </Space>
          </Form.Item>
        </Form>
      </Card>

      <Card>
        <Table
          size="small"
          columns={allColumns}
          dataSource={data}
          rowKey={rowKey}
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{
            current: page,
            pageSize,
            total,
            showSizeChanger: true,
            showQuickJumper: true,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p, ps) => { setPage(p); setPageSize(ps) },
          }}
        />
      </Card>
    </PageContainer>
  )
}
