import BrandLogo from '../../components/common/BrandLogo'
import { useState } from 'react'
import { Form, Input, Button, message } from 'antd'
import { UserOutlined, LockOutlined, ArrowLeftOutlined, SafetyCertificateOutlined } from '@ant-design/icons'
import { Link, useNavigate } from 'react-router-dom'
import { wmsAuthApi } from '../../api/wmsAuth'
import { setSession } from '../../api/wmsAuthStorage'
import { staffReturn } from '../../api/staffPaths'
import { assetUrl } from '../../config/platform'
import './WmsLogin.css'

export default function WmsLogin() {
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  const onFinish = async (values: { username: string; password: string }) => {
    setLoading(true)
    try {
      const res = await wmsAuthApi.login(values.username, values.password)
      setSession(res.data.token, res.data.user)
      message.success('登录成功')
      const next = new URLSearchParams(window.location.search).get('return')
      navigate(staffReturn(next))
    } catch {
      // error already surfaced by client.ts response interceptor
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="hm-login-page">
      <aside className="hm-login-showcase" aria-label="汇铭智造平台介绍">
        <img className="hm-login-showcase-bg" src={assetUrl('/portal/factory-smt.png')} alt="" aria-hidden="true" />
        <div className="hm-login-showcase-top">
          <Link to="/" className="hm-login-brand">
            <BrandLogo variant="wordmark" />
            <span>汇铭智造平台</span>
          </Link>
          <span className="hm-login-badge">员工统一认证</span>
        </div>

        <div className="hm-login-hero">
          <div className="hm-login-kicker">HUIMING INTELLIGENT MANUFACTURING</div>
          <h1>连接经营、仓储与现场制造的一体化工作台</h1>
          <p>一次登录，按岗位权限进入 ERP 经营管理、WMS 仓储管理与制造运营中心，沿真实单据与产线记录协同作业。</p>
          <div className="hm-login-pillars">
            <div className="hm-login-pillar">
              <strong>ERP 经营与计划</strong>
              <span>采购协同、生产订单与 BOM 齐套</span>
            </div>
            <div className="hm-login-pillar">
              <strong>WMS 仓储与流转</strong>
              <span>扫码入出库、库存盘点、审批与核销</span>
            </div>
            <div className="hm-login-pillar">
              <strong>制造运营中心</strong>
              <span>设备档案、工序目录、产品追溯与质量</span>
            </div>
            <div className="hm-login-pillar">
              <strong>三维生产基地</strong>
              <span>76 台设备与 11 道工序空间映射</span>
            </div>
          </div>
        </div>

        <div className="hm-login-showcase-foot">
          <span>汇铭智能 · 统一员工身份校验</span>
          <span>内部业务数据仅向已授权账号开放</span>
        </div>
      </aside>

      <main className="hm-login-panel">
        <div className="hm-login-panel-top">
          <Link to="/" className="hm-login-back">
            <ArrowLeftOutlined /> 返回应用中心
          </Link>
        </div>

        <div className="hm-login-card-wrap">
          <section className="hm-login-card" aria-label="员工登录">
            <div className="hm-login-card-head">
              <div className="hm-login-mobile-brand">
                <BrandLogo variant="wordmark" size="large" />
              </div>
              <h2>员工登录</h2>
              <p>请输入您的汇铭智造平台账号与密码以继续访问。</p>
            </div>

            <Form layout="vertical" onFinish={onFinish} requiredMark={false}>
              <Form.Item
                label="用户名"
                name="username"
                rules={[{ required: true, message: '请输入用户名' }]}
              >
                <Input size="large" prefix={<UserOutlined />} placeholder="请输入员工用户名" autoFocus autoComplete="username" />
              </Form.Item>
              <Form.Item
                label="密码"
                name="password"
                rules={[{ required: true, message: '请输入密码' }]}
              >
                <Input.Password size="large" prefix={<LockOutlined />} placeholder="请输入登录密码" autoComplete="current-password" />
              </Form.Item>
              <Form.Item style={{ marginTop: 24, marginBottom: 0 }}>
                <Button type="primary" htmlType="submit" size="large" block loading={loading} className="hm-login-submit">
                  登录系统
                </Button>
              </Form.Item>
            </Form>

            <div className="hm-login-note">
              <SafetyCertificateOutlined style={{ color: '#0b8573' }} />
              <span>登录后将自动返回您先前访问的工作台页面</span>
            </div>
          </section>
        </div>

        <div className="hm-login-panel-foot">汇铭智造平台 · 生产运营与仓储管理系统</div>
      </main>
    </div>
  )
}
