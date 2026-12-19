import { useState, useEffect } from 'react'
import { Card, Table, Button, Space, Form, Input, Select, Switch, Typography, message, Popconfirm } from 'antd'
import { PlusOutlined, DeleteOutlined, SaveOutlined } from '@ant-design/icons'
import { wmsAuthApi, wmsApprovalChainApi } from '../../api/wmsAuth'

const { Title } = Typography
const { Option } = Select

interface WmsUserRow {
  id: number
  username: string
  displayName: string
  isAdmin: boolean
  isActive: boolean
}

interface ChainStep {
  id?: number
  label: string
  approverUserId?: number
}

export default function WmsApprovalChainAdmin() {
  const [users, setUsers] = useState<WmsUserRow[]>([])
  const [steps, setSteps] = useState<ChainStep[]>([])
  const [loading, setLoading] = useState(false)
  const [savingChain, setSavingChain] = useState(false)
  const [createForm] = Form.useForm()

  const fetchAll = async () => {
    setLoading(true)
    try {
      const [uRes, cRes] = await Promise.all([wmsAuthApi.listUsers(), wmsApprovalChainApi.list()])
      setUsers(uRes.data)
      setSteps(cRes.data.map((s: { id: number; label: string; approverUserId: number }) => ({
        id: s.id, label: s.label, approverUserId: s.approverUserId,
      })))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchAll() }, [])

  const addStep = () => setSteps([...steps, { label: '', approverUserId: undefined }])
  const removeStep = (idx: number) => setSteps(steps.filter((_, i) => i !== idx))
  const updateStep = (idx: number, patch: Partial<ChainStep>) =>
    setSteps(steps.map((s, i) => (i === idx ? { ...s, ...patch } : s)))

  const saveChain = async () => {
    if (steps.length === 0) {
      message.error('至少需要一个审批步骤')
      return
    }
    if (steps.some(s => !s.label || !s.approverUserId)) {
      message.error('每个步骤都需要填写名称并选择审批人')
      return
    }
    setSavingChain(true)
    try {
      await wmsApprovalChainApi.update(steps.map(s => ({ label: s.label, approver_user_id: s.approverUserId! })))
      message.success('审批链已保存')
      fetchAll()
    } finally {
      setSavingChain(false)
    }
  }

  const createUser = async () => {
    const vals = await createForm.validateFields()
    await wmsAuthApi.createUser(vals)
    message.success('用户已创建')
    createForm.resetFields()
    fetchAll()
  }

  const toggleActive = async (u: WmsUserRow) => {
    await wmsAuthApi.updateUser(u.id, { is_active: !u.isActive })
    fetchAll()
  }

  const userColumns = [
    { title: '用户名', dataIndex: 'username', width: 120 },
    { title: '姓名', dataIndex: 'displayName', width: 120 },
    {
      title: '管理员', dataIndex: 'isAdmin', width: 80,
      render: (v: boolean) => (v ? '是' : '否'),
    },
    {
      title: '状态', dataIndex: 'isActive', width: 100,
      render: (v: boolean, r: WmsUserRow) => (
        <Popconfirm title={v ? '确认禁用该用户？' : '确认启用该用户？'} onConfirm={() => toggleActive(r)}>
          <Switch checked={v} checkedChildren="启用" unCheckedChildren="禁用" size="small" />
        </Popconfirm>
      ),
    },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>审批链配置</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 管理员 / 审批链配置</div>
      </div>

      <Card size="small" title="出库审批链（按顺序逐级审批）" style={{ marginBottom: 12 }}
        extra={<Button type="primary" icon={<SaveOutlined />} loading={savingChain} onClick={saveChain}>保存</Button>}>
        <Space direction="vertical" style={{ width: '100%' }}>
          {steps.map((step, idx) => (
            <Space key={idx} style={{ width: '100%' }}>
              <span style={{ width: 24, textAlign: 'center', color: '#999' }}>{idx + 1}</span>
              <Input
                placeholder="步骤名称，如 仓管"
                value={step.label}
                style={{ width: 160 }}
                onChange={e => updateStep(idx, { label: e.target.value })}
              />
              <Select
                placeholder="选择审批人"
                style={{ width: 200 }}
                value={step.approverUserId}
                onChange={v => updateStep(idx, { approverUserId: v })}
              >
                {users.filter(u => u.isActive).map(u => (
                  <Option key={u.id} value={u.id}>{u.displayName}（{u.username}）</Option>
                ))}
              </Select>
              <Button icon={<DeleteOutlined />} danger onClick={() => removeStep(idx)} />
            </Space>
          ))}
          <Button icon={<PlusOutlined />} onClick={addStep} block>添加审批步骤</Button>
        </Space>
      </Card>

      <Card size="small" title="新建用户" style={{ marginBottom: 12 }}>
        <Form form={createForm} layout="inline">
          <Form.Item name="username" rules={[{ required: true, message: '用户名必填' }]}>
            <Input placeholder="用户名" />
          </Form.Item>
          <Form.Item name="password" rules={[{ required: true, message: '密码必填' }]}>
            <Input.Password placeholder="密码" />
          </Form.Item>
          <Form.Item name="display_name" rules={[{ required: true, message: '姓名必填' }]}>
            <Input placeholder="姓名" />
          </Form.Item>
          <Form.Item name="is_admin" valuePropName="checked" initialValue={false}>
            <Switch checkedChildren="管理员" unCheckedChildren="普通用户" />
          </Form.Item>
          <Form.Item>
            <Button type="primary" icon={<PlusOutlined />} onClick={createUser}>创建</Button>
          </Form.Item>
        </Form>
      </Card>

      <Card size="small" title="用户列表">
        <Table dataSource={users} columns={userColumns} rowKey="id" loading={loading}
          size="small" pagination={false} />
      </Card>
    </div>
  )
}
