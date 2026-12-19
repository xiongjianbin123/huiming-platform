import { Menu } from 'antd'
import { useNavigate, useLocation } from 'react-router-dom'
import {
  DashboardOutlined,
  ShoppingCartOutlined,
  InboxOutlined,
  ToolOutlined,
  DatabaseOutlined,
  ApartmentOutlined,
  ArrowLeftOutlined,
} from '@ant-design/icons'

const menuItems = [
  {
    key: 'dashboard',
    icon: <DashboardOutlined />,
    label: '工作台',
  },
  {
    key: 'sales',
    icon: <ShoppingCartOutlined />,
    label: '销售管理',
    children: [
      { key: 'forecast', label: '预测单' },
    ],
  },
  {
    key: 'purchase',
    icon: <InboxOutlined />,
    label: '采购管理',
    children: [
      { key: 'purchase/requests', label: '采购申请单' },
      { key: 'purchase/receipts', label: '采购入库单' },
    ],
  },
  {
    key: 'production',
    icon: <ToolOutlined />,
    label: '生产管理',
    children: [
      { key: 'production/orders', label: '生产订单' },
      { key: 'production/requisitions', label: '生产领料单' },
      { key: 'production/operation-plans', label: '工序计划' },
      { key: 'production/operation-reports', label: '工序汇报' },
    ],
  },
  {
    key: 'inventory',
    icon: <DatabaseOutlined />,
    label: '库存管理',
    children: [
      { key: 'inventory/current', label: '即时库存' },
      { key: 'inventory/finished-receipts', label: '成品入库单' },
      { key: 'inventory/dispatches', label: '出库单' },
    ],
  },
  {
    key: 'bom',
    icon: <ApartmentOutlined />,
    label: '基础资料',
    children: [
      { key: 'bom/list', label: '物料清单BOM' },
      { key: 'materials/raw', label: '物料原料' },
      { key: 'materials/finished', label: '物料成品' },
    ],
  },
]

const portalItem = [
  { key: '__portal__', icon: <ArrowLeftOutlined />, label: '返回主页' },
]

export default function Sidebar() {
  const navigate = useNavigate()
  const location = useLocation()
  const selectedKey = location.pathname.replace(/^\//, '')

  const defaultOpenKeys = ['sales', 'purchase', 'production', 'inventory', 'bom']

  return (
    <>
      <Menu
        theme="dark"
        mode="inline"
        selectedKeys={[selectedKey]}
        defaultOpenKeys={defaultOpenKeys}
        items={menuItems}
        onClick={({ key }) => navigate(`/${key}`)}
        style={{ borderRight: 0, marginTop: 6 }}
      />
      <div className="hm-sider-footer" style={{ marginTop: 10 }}>
        <Menu
          theme="dark"
          mode="inline"
          selectable={false}
          items={portalItem}
          onClick={() => navigate('/')}
          style={{ borderRight: 0 }}
        />
      </div>
    </>
  )
}
