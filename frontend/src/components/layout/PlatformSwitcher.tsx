import { Button, Dropdown } from 'antd'
import { AppstoreOutlined, ExportOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { platformApps } from '../../config/platform'

export default function PlatformSwitcher() {
  return <Dropdown trigger={['click']} menu={{ items: platformApps.map(app => ({
    key: app.id,
    label: app.external
      ? <a href={app.href} target="_blank" rel="noopener noreferrer">{app.name} <ExportOutlined /></a>
      : <Link to={app.href}>{app.name}</Link>,
  })) }}>
    <Button type="text" icon={<AppstoreOutlined />} aria-label="切换系统">切换系统</Button>
  </Dropdown>
}
