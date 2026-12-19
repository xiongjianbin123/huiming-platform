import BrandLogo from '../common/BrandLogo'
import PlatformSwitcher from './PlatformSwitcher'
import '../../styles/platform-shell.css'
import { useState } from 'react'
import { Layout, Menu, Avatar, Popconfirm } from 'antd'
import {
  InboxOutlined, ExportOutlined, DatabaseOutlined,
  AppstoreOutlined, HomeOutlined,
  UserOutlined, MenuFoldOutlined, MenuUnfoldOutlined,
  ArrowLeftOutlined, CheckSquareOutlined, SettingOutlined,
  ProfileOutlined, DashboardOutlined, SwapOutlined,
  WarningOutlined, DeleteOutlined,
} from '@ant-design/icons'
import { Navigate, Outlet, useNavigate, useLocation } from 'react-router-dom'
import { getUser, getToken, clearSession } from '../../api/wmsAuthStorage'
import { wmsAuthApi } from '../../api/wmsAuth'

const { Sider, Header, Content } = Layout

export default function WmsLayout() {
  const [collapsed, setCollapsed] = useState(false)
  const [user, setUser] = useState(getUser())
  const navigate = useNavigate()
  const location = useLocation()
  const selectedKey = location.pathname.replace(/^\//, '')

  if (!getToken()) {
    return <Navigate to={'/wms/login?return=' + encodeURIComponent(location.pathname + location.search)} replace />
  }

  const logout = async () => {
    try { await wmsAuthApi.logout() } catch { /* ignore */ }
    clearSession()
    setUser(null)
    navigate('/wms/login?return=' + encodeURIComponent(location.pathname + location.search))
  }

  const menuItems = [
    { key: 'wms/dashboard', icon: <DashboardOutlined />, label: '数据看板' },
    { key: 'wms/inbound', icon: <InboxOutlined />, label: '扫码入库' },
    { key: 'wms/outbound', icon: <ExportOutlined />, label: '扫码出库' },
    { key: 'wms/transfer', icon: <SwapOutlined />, label: '调拨单' },
    { key: 'wms/approvals', icon: <CheckSquareOutlined />, label: '待我审批' },
    { key: 'wms/inventory', icon: <DatabaseOutlined />, label: '库存查询' },
    { key: 'wms/stocktake', icon: <ProfileOutlined />, label: '库存盘点' },
    { key: 'wms/obsolete', icon: <WarningOutlined />, label: '呆滞物料' },
    { key: 'wms/writeoff', icon: <DeleteOutlined />, label: '报废/损耗核销' },
    { key: 'wms/products', icon: <AppstoreOutlined />, label: '物料管理' },
    { key: 'wms/warehouses', icon: <HomeOutlined />, label: '仓库管理' },
    ...(user?.isAdmin
      ? [{ key: 'wms/admin/approval-chain', icon: <SettingOutlined />, label: '审批链配置' }]
      : []),
  ]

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
          {!collapsed && <span className="hm-sider-tag">WMS</span>}
        </div>

        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[selectedKey]}
          items={menuItems}
          onClick={({ key }) => navigate(`/${key}`)}
          style={{ borderRight: 0, marginTop: 6, flex: 1 }}
        />

        <div className="hm-sider-footer">
          <Menu
            theme="dark"
            mode="inline"
            selectable={false}
            items={[{ key: 'portal', icon: <ArrowLeftOutlined />, label: '返回主页' }]}
            onClick={() => navigate('/')}
            style={{ borderRight: 0 }}
          />
        </div>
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
            title="退出登录"
            description="确认退出登录？"
            onConfirm={logout}
            okText="退出"
            cancelText="取消"
          >
            <div className="hm-user-pill" role="button" tabIndex={0}>
              <span className="hm-user-pill-name">
                {user?.displayName || '未登录'}{user?.isAdmin ? '（管理员）' : ''}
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
