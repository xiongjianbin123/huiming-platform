import BrandLogo from '../../components/common/BrandLogo'
import { useEffect, useState } from 'react'
import { Alert, Button, Card, Empty, Spin } from 'antd'
import { ArrowLeftOutlined, VideoCameraOutlined, ExportOutlined, LoginOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import PlatformSwitcher from '../../components/layout/PlatformSwitcher'
import { monitoringConnections } from '../../config/platform'
import type { MonitoringConnection } from '../../config/platform'
import './Portal.css'

export default function Monitoring() {
  const [connections, setConnections] = useState<MonitoringConnection[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    document.body.classList.add('hm-portal-body')
    const controller = new AbortController()
    fetch('/platform-links.json', { cache: 'no-store', signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error('Configuration unavailable'); return response.json() })
      .then(data => setConnections(monitoringConnections(data)))
      .catch(error => { if (error.name !== 'AbortError') setFailed(true) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => { controller.abort(); document.body.classList.remove('hm-portal-body') }
  }, [])

  return <div className="hm-portal">
    <header className="hm-header"><div className="hm-header-inner">
      <Link className="hm-brand" to="/"><BrandLogo variant="wordmark" /><span className="hm-brand-name">汇铭智造平台</span></Link>
      <span className="hm-monitor-switch"><PlatformSwitcher /></span>
    </div></header>
    <main className="hm-main">
      <Link to="/" className="hm-back-link"><ArrowLeftOutlined /> 返回平台首页</Link>
      <div className="hm-intro"><div><p className="hm-intro-label">生产现场</p><h1>视频监控</h1><p className="hm-intro-description">集中访问监控平台与录像机，在原系统完成登录。</p></div><VideoCameraOutlined className="hm-monitor-symbol" /></div>
      <Card title="内部监控工作台" className="hm-monitor-workbench-card">
        <div className="hm-monitor-workbench-row">
          <p>登录员工工作台，登记实际网址、关联基地对象并查看核对履历。内部地址只向已授权员工开放。</p>
          <Link to="/manufacturing?section=monitoring" className="hm-monitor-workbench-btn">进入现场监控工作台 <ExportOutlined /></Link>
        </div>
      </Card>
      {failed && <Alert type="warning" showIcon title="暂时无法读取监控入口，请刷新后重试。" />}
      {loading ? <div className="hm-monitor-empty"><Spin description="读取监控入口"><div style={{ height: 80 }} /></Spin></div>
        : connections.length ? <div className="hm-monitor-grid">{connections.map((connection, index) => <Card key={`${connection.url}-${index}`} title={connection.name} extra={<VideoCameraOutlined />}>
          <p className="hm-monitor-copy">使用监控系统自己的账号登录。登录页面将在新标签页中打开。</p>
          <Button type="primary" icon={<LoginOutlined />} href={connection.loginUrl} target="_blank" rel="noopener noreferrer">打开登录页</Button>
          {connection.loginUrl !== connection.url && <Button type="link" icon={<ExportOutlined />} href={connection.url} target="_blank" rel="noopener noreferrer">进入监控页面</Button>}
        </Card>)}</div>
        : !failed && <div className="hm-monitor-empty"><Empty image={<VideoCameraOutlined style={{ fontSize: 48, color: '#70a591' }} />} description={<><h2>监控入口已预留</h2><p>添加监控平台或录像机的网页登录地址后，即可从这里进入。</p></>} /></div>}
      <div className="hm-monitor-login-note"><LoginOutlined /><div><h2>登录原监控系统</h2><p>账号、密码及验证码在原系统页面输入。平台只提供访问入口；是否需要重新登录，由原系统的会话状态决定。</p></div></div>
    </main>
  </div>
}
