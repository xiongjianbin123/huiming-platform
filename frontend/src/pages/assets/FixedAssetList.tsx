import { useState, useEffect } from 'react'
import {
  Card, Table, Button, Tag, Space, Form, Input, Select, DatePicker,
  InputNumber, Drawer, Row, Col, Statistic, Popconfirm, message, Typography
} from 'antd'
import {
  PlusOutlined, SearchOutlined, ReloadOutlined,
  ToolOutlined, StopOutlined, CheckCircleOutlined, ScanOutlined
} from '@ant-design/icons'
import { fixedAssetApi } from '../../api/modules'
import ScannerModal from '../../components/scanner/ScannerModal'

const { Option } = Select
const { Title } = Typography

const STATUS_COLOR: Record<string, string> = {
  在用: 'green', 闲置: 'orange', 报废: 'red', 转移: 'blue',
}

const CATEGORIES = ['生产设备', '办公设备', '电子设备', '运输设备', '房屋建筑', '其他']
const DEPARTMENTS = ['生产部', '研发部', '销售部', '采购部', '财务部', '行政部', '质检部']

interface Asset {
  id: number
  资产编码?: string
  资产名称?: string
  资产分类?: string
  规格型号?: string
  存放地点?: string
  使用部门?: string
  使用人?: string
  供应商?: string
  购置日期?: string
  购置金额?: number
  使用年限?: number
  残值率?: number
  累计折旧?: number
  净值?: number
  资产状态?: string
  备注?: string
}

export default function FixedAssetList() {
  const [data, setData] = useState<Asset[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [pageSize] = useState(20)
  const [loading, setLoading] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editRecord, setEditRecord] = useState<Asset | null>(null)
  const [stats, setStats] = useState<Record<string, number>>({})
  const [searchForm] = Form.useForm()
  const [editForm] = Form.useForm()
  const [scannerOpen, setScannerOpen] = useState(false)
  const [scanTarget, setScanTarget] = useState<'search' | 'form'>('search')

  const fetchData = async (p = page, extra?: Record<string, unknown>) => {
    setLoading(true)
    try {
      const params = { page: p, page_size: pageSize, ...extra }
      const res = await fixedAssetApi.list(params)
      setData(res.data.items)
      setTotal(res.data.total)
    } finally {
      setLoading(false)
    }
  }

  const fetchStats = async () => {
    try {
      const res = await fixedAssetApi.stats()
      setStats(res.data)
    } catch {}
  }

  useEffect(() => { fetchData(); fetchStats() }, [])

  const onSearch = () => {
    const vals = searchForm.getFieldsValue()
    setPage(1)
    fetchData(1, { keyword: vals.keyword, 资产状态: vals.资产状态, 资产分类: vals.资产分类 })
  }

  const onReset = () => { searchForm.resetFields(); setPage(1); fetchData(1) }

  const openScan = (target: 'search' | 'form') => { setScanTarget(target); setScannerOpen(true) }

  const onScanResult = (value: string) => {
    if (scanTarget === 'search') {
      searchForm.setFieldValue('keyword', value)
      onSearch()
    } else {
      editForm.setFieldValue('资产编码', value)
    }
  }

  const openCreate = () => { setEditRecord(null); editForm.resetFields(); setDrawerOpen(true) }
  const openEdit = (r: Asset) => { setEditRecord(r); editForm.setFieldsValue(r); setDrawerOpen(true) }

  const onSave = async () => {
    const vals = await editForm.validateFields()
    if (vals.购置日期?.format) vals.购置日期 = vals.购置日期.format('YYYY-MM-DD')
    if (editRecord) {
      await fixedAssetApi.update(editRecord.id, vals)
      message.success('更新成功')
    } else {
      await fixedAssetApi.create(vals)
      message.success('新建成功')
    }
    setDrawerOpen(false)
    fetchData()
    fetchStats()
  }

  const onStatusChange = async (id: number, action: 'scrap' | 'idle' | 'activate') => {
    await fixedAssetApi[action](id)
    message.success('状态已更新')
    fetchData()
    fetchStats()
  }

  const onDelete = async (id: number) => {
    await fixedAssetApi.remove(id)
    message.success('删除成功')
    fetchData()
    fetchStats()
  }

  const columns = [
    { title: '资产编码', dataIndex: '资产编码', width: 120, fixed: 'left' as const },
    { title: '资产名称', dataIndex: '资产名称', width: 180, ellipsis: true },
    { title: '资产分类', dataIndex: '资产分类', width: 100 },
    { title: '规格型号', dataIndex: '规格型号', width: 150, ellipsis: true },
    { title: '使用部门', dataIndex: '使用部门', width: 100 },
    { title: '使用人', dataIndex: '使用人', width: 80 },
    { title: '购置日期', dataIndex: '购置日期', width: 110 },
    {
      title: '购置金额(元)', dataIndex: '购置金额', width: 120, align: 'right' as const,
      render: (v: number) => v != null ? v.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) : '-',
    },
    {
      title: '净值(元)', dataIndex: '净值', width: 110, align: 'right' as const,
      render: (v: number) => v != null ? v.toLocaleString('zh-CN', { minimumFractionDigits: 2 }) : '-',
    },
    { title: '使用年限', dataIndex: '使用年限', width: 80, align: 'center' as const, render: (v: number) => v ? `${v}年` : '-' },
    {
      title: '资产状态', dataIndex: '资产状态', width: 90, align: 'center' as const,
      render: (v: string) => <Tag color={STATUS_COLOR[v] || 'default'}>{v || '-'}</Tag>,
    },
    {
      title: '操作', width: 180, fixed: 'right' as const,
      render: (_: unknown, r: Asset) => (
        <Space size={4}>
          <Button size="small" type="link" onClick={() => openEdit(r)}>编辑</Button>
          {r.资产状态 !== '在用' && (
            <Button size="small" type="link" icon={<CheckCircleOutlined />} onClick={() => onStatusChange(r.id, 'activate')}>在用</Button>
          )}
          {r.资产状态 === '在用' && (
            <Button size="small" type="link" icon={<ToolOutlined />} style={{ color: 'orange' }} onClick={() => onStatusChange(r.id, 'idle')}>闲置</Button>
          )}
          {r.资产状态 !== '报废' && (
            <Popconfirm title="确认报废此资产？" onConfirm={() => onStatusChange(r.id, 'scrap')}>
              <Button size="small" type="link" danger icon={<StopOutlined />}>报废</Button>
            </Popconfirm>
          )}
          <Popconfirm title="确认删除？" onConfirm={() => onDelete(r.id)}>
            <Button size="small" type="link" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>固定资产管理</Title>
        <div style={{ color: '#999', fontSize: 12 }}>资产管理 / 固定资产</div>
      </div>

      {/* 统计卡片 */}
      <Row gutter={16} style={{ marginBottom: 16 }}>
        {[
          { title: '资产总数', value: stats['总数量'] || 0, suffix: '项', color: '#1664FF' },
          { title: '资产原值', value: stats['原值合计'] || 0, suffix: '元', color: '#52c41a', precision: 2 },
          { title: '资产净值', value: stats['净值合计'] || 0, suffix: '元', color: '#faad14', precision: 2 },
          { title: '累计折旧', value: stats['累计折旧'] || 0, suffix: '元', color: '#ff4d4f', precision: 2 },
        ].map(item => (
          <Col span={6} key={item.title}>
            <Card size="small" bodyStyle={{ padding: '12px 16px' }}>
              <Statistic
                title={item.title}
                value={item.value}
                suffix={item.suffix}
                precision={item.precision}
                valueStyle={{ color: item.color, fontSize: 20 }}
              />
            </Card>
          </Col>
        ))}
      </Row>

      {/* 搜索栏 */}
      <Card size="small" style={{ marginBottom: 12 }}>
        <Form form={searchForm} layout="inline">
          <Form.Item name="keyword">
            <Input placeholder="资产编码/名称/部门/使用人" style={{ width: 220 }} allowClear />
          </Form.Item>
          <Form.Item name="资产状态">
            <Select placeholder="资产状态" style={{ width: 120 }} allowClear>
              {Object.keys(STATUS_COLOR).map(s => <Option key={s} value={s}>{s}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item name="资产分类">
            <Select placeholder="资产分类" style={{ width: 120 }} allowClear>
              {CATEGORIES.map(c => <Option key={c} value={c}>{c}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" icon={<SearchOutlined />} onClick={onSearch}>查询</Button>
              <Button icon={<ReloadOutlined />} onClick={onReset}>重置</Button>
              <Button icon={<ScanOutlined />} onClick={() => openScan('search')}>扫码查询</Button>
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新建</Button>
            </Space>
          </Form.Item>
        </Form>
      </Card>

      {/* 数据表格 */}
      <Card size="small">
        <Table
          dataSource={data}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 1400 }}
          size="small"
          pagination={{
            current: page, pageSize, total,
            showSizeChanger: false,
            showTotal: t => `共 ${t} 条`,
            onChange: p => { setPage(p); fetchData(p) },
          }}
        />
      </Card>

      {/* 新建/编辑抽屉 */}
      <Drawer
        title={editRecord ? '编辑固定资产' : '新建固定资产'}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        width={600}
        footer={
          <div style={{ textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setDrawerOpen(false)}>取消</Button>
              <Button type="primary" onClick={onSave}>保存</Button>
            </Space>
          </div>
        }
      >
        <Form form={editForm} layout="vertical">
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="资产编码" label="资产编码" rules={[{ required: true, message: '请输入资产编码' }]}>
                <Input
                  placeholder="如 FA-2024-001"
                  suffix={
                    <ScanOutlined
                      style={{ color: '#1664FF', cursor: 'pointer' }}
                      onClick={() => openScan('form')}
                    />
                  }
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="资产名称" label="资产名称" rules={[{ required: true, message: '请输入资产名称' }]}>
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="资产分类" label="资产分类">
                <Select allowClear>
                  {CATEGORIES.map(c => <Option key={c} value={c}>{c}</Option>)}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="规格型号" label="规格型号">
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="使用部门" label="使用部门">
                <Select allowClear>
                  {DEPARTMENTS.map(d => <Option key={d} value={d}>{d}</Option>)}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="使用人" label="使用人">
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="存放地点" label="存放地点">
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="供应商" label="供应商">
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="购置日期" label="购置日期">
                <DatePicker style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="购置金额" label="购置金额(元)">
                <InputNumber style={{ width: '100%' }} min={0} precision={2} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="使用年限" label="使用年限(年)">
                <InputNumber style={{ width: '100%' }} min={1} max={50} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="残值率" label="残值率(%)">
                <InputNumber style={{ width: '100%' }} min={0} max={100} precision={2} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="累计折旧" label="累计折旧(元)">
                <InputNumber style={{ width: '100%' }} min={0} precision={2} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="资产状态" label="资产状态" initialValue="在用">
                <Select>
                  {Object.keys(STATUS_COLOR).map(s => <Option key={s} value={s}>{s}</Option>)}
                </Select>
              </Form.Item>
            </Col>
            <Col span={24}>
              <Form.Item name="备注" label="备注">
                <Input.TextArea rows={3} />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Drawer>

      <ScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onResult={onScanResult}
        title={scanTarget === 'search' ? '扫码查询资产' : '扫码填入编码'}
      />
    </div>
  )
}
