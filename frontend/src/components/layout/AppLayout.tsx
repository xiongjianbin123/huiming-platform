import BrandLogo from '../common/BrandLogo'
import PlatformSwitcher from './PlatformSwitcher'
import '../../styles/platform-shell.css'
import { useContext, useState } from 'react'
import { Layout, Avatar, Popconfirm } from 'antd'
import { MenuFoldOutlined, MenuUnfoldOutlined, UserOutlined } from '@ant-design/icons'
import { Outlet, useNavigate } from 'react-router-dom'
import Sidebar from './Sidebar'
import { StaffIdentity } from '../common/staffIdentityContext'
import { wmsAuthApi } from '../../api/wmsAuth'
import { clearSession } from '../../api/wmsAuthStorage'

const { Sider, Header, Content } = Layout

export default function AppLayout() {
  const [collapsed, setCollapsed] = useState(false)
  const currentUser = useContext(StaffIdentity)
  const navigate = useNavigate()
  const logout = async () => {
    try { await wmsAuthApi.logout() } finally { clearSession(); navigate('/wms/login?return=' + encodeURIComponent(window.location.pathname + window.location.search)) }
  }

  return (
    <Layout className="hm-business-layout" style={{ minHeight: '100vh' }}>

      <Sider
        width={224}
        collapsible
        breakpoint="md"
        onBreakpoint={setCollapsed}
        collapsed={collapsed}
        trigger={null}
        style={{ overflow: 'auto', height: '100vh', position: 'fixed', left: 0, top: 0, bottom: 0 }}
      >
        <div className={`hm-sider-brand${collapsed ? ' is-collapsed' : ''}`}>
          <BrandLogo variant={collapsed ? 'mark' : 'wordmark'} />
          {!collapsed && <span className="hm-sider-tag">ERP</span>}
        </div>
        <Sidebar />
      </Sider>

      <Layout style={{ marginLeft: collapsed ? 80 : 224, transition: 'margin-left 0.2s ease' }}>
        <Header className="hm-business-header">
          <div className="hm-header-tools">
            <button className="hm-collapse-button" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? '展开导航' : '收起导航'}>
              {collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            </button>
            <PlatformSwitcher />
          </div>
          <Popconfirm
            title="退出员工登录"
            description="退出后需重新登录才能访问内部数据。"
            onConfirm={logout}
            okText="退出"
            cancelText="取消"
          >
            <div className="hm-user-pill" role="button" tabIndex={0}>
              <span className="hm-user-pill-name">
                {currentUser?.displayName || currentUser?.username || '员工登录'}
              </span>
              <Avatar size={28} icon={<UserOutlined />} style={{ background: '#0b8573' }} />
            </div>
          </Popconfirm>
        </Header>

        <Content style={{ margin: '20px 22px', minHeight: 'calc(100vh - 96px)' }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
