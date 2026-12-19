import { useState, useEffect } from 'react'
import { Modal, Select, Button, Typography, Space } from 'antd'
import { UserOutlined } from '@ant-design/icons'

const { Title, Text } = Typography

const STORAGE_KEY = 'erp_current_user'

const PRESET_USERS = [
  '管理员', '张三', '李四', '王五', '赵六',
  '仓库-甲', '仓库-乙', '生产-甲', '生产-乙', '采购员',
]

export function getCurrentUser(): string {
  return localStorage.getItem(STORAGE_KEY) || ''
}

export function setCurrentUser(name: string) {
  localStorage.setItem(STORAGE_KEY, name)
}

export default function UserSelector() {
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState<string>('')

  useEffect(() => {
    const saved = getCurrentUser()
    if (!saved) setOpen(true)
  }, [])

  const confirm = () => {
    if (!selected) return
    setCurrentUser(selected)
    setOpen(false)
  }

  return (
    <Modal
      open={open}
      closable={false}
      maskClosable={false}
      footer={null}
      width={340}
      centered
    >
      <div style={{ textAlign: 'center', padding: '16px 0' }}>
        <div style={{
          width: 60, height: 60, borderRadius: '50%',
          background: '#1664FF', margin: '0 auto 16px',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>
          <UserOutlined style={{ fontSize: 28, color: '#fff' }} />
        </div>
        <Title level={4} style={{ margin: '0 0 8px' }}>你是谁？</Title>
        <Text type="secondary">选择后自动记住，下次无需再选</Text>

        <Space direction="vertical" style={{ width: '100%', marginTop: 24 }}>
          <Select
            style={{ width: '100%' }}
            placeholder="选择或输入你的名字"
            showSearch
            allowClear
            size="large"
            value={selected || undefined}
            onChange={v => setSelected(v)}
            options={PRESET_USERS.map(u => ({ label: u, value: u }))}
            filterOption={(input, option) =>
              (option?.label as string)?.includes(input)
            }
            dropdownRender={menu => (
              <>
                {menu}
                <div style={{ padding: '4px 8px', borderTop: '1px solid #f0f0f0' }}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    可直接输入自定义名字后按回车
                  </Text>
                </div>
              </>
            )}
            onSearch={() => {}}
          />
          <Button
            type="primary"
            block
            size="large"
            disabled={!selected}
            onClick={confirm}
          >
            进入系统
          </Button>
        </Space>
      </div>
    </Modal>
  )
}
