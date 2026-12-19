import BrandLogo from '../../components/common/BrandLogo'
import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRightOutlined, DatabaseOutlined, ScanOutlined, ApartmentOutlined, ExportOutlined, BlockOutlined, VideoCameraOutlined, PlayCircleFilled, SafetyCertificateOutlined } from '@ant-design/icons'
import './Portal.css'

import { assetUrl, platformApps } from '../../config/platform'

const MES_URL = platformApps.find(app => app.id === 'mes')!.href
const FACTORY_URL = platformApps.find(app => app.id === 'factory')!.href

export default function Portal() {
  useEffect(() => {
    document.body.classList.add('hm-portal-body')
    return () => document.body.classList.remove('hm-portal-body')
  }, [])

  return (
    <div className="hm-portal">
      <header className="hm-header">
        <div className="hm-header-inner">
          <div className="hm-brand"><BrandLogo variant="wordmark" /><span className="hm-brand-name">汇铭智造平台</span></div>
          <span className="hm-header-label">应用中心</span>
        </div>
      </header>
      <main className="hm-main">
        <div className="hm-intro">
          <div>
            <p className="hm-intro-label">业务与现场，在这里连接</p>
            <h1>生产运营工作台</h1>
            <p className="hm-intro-description">管理经营与库存，连接生产执行，走进三维工厂。</p>
          </div>
          <div className="hm-intro-actions">
            <Link className="hm-lighthouse-cta" to="/lighthouse" aria-label="进入汇铭灯塔级透明制造与验厂中心">
              <SafetyCertificateOutlined />
              <span>
                <strong>灯塔级数字验厂中心</strong>
                <small>单品溯源 · 质量拦截 · 76 台装备</small>
              </span>
              <ArrowRightOutlined />
            </Link>
            <Link className="hm-tour-cta" to="/tour" aria-label="开启汇铭智造平台全局在线语音导览">
              <PlayCircleFilled />
              <span>
                <strong>全局在线语音导览</strong>
                <small>~9 分钟 · 平台实景 × 3D 基地 × 玄系列硬件</small>
              </span>
              <ArrowRightOutlined />
            </Link>
            <div className="hm-platform-map" aria-hidden="true"><span>经营</span><i /><span>仓储</span><i /><span>制造</span><i /><span>空间</span></div>
          </div>
        </div>
        <div className="hm-workspace">
          <section className="hm-systems" aria-labelledby="hm-systems-title">
            <div className="hm-section-heading"><h2 id="hm-systems-title">业务系统</h2><span>选择系统开始工作</span></div>
            <nav className="hm-system-list" aria-label="业务系统入口">
              <Link className="hm-system-card" to="/manufacturing" aria-label="进入制造运营中心">
                <span className="hm-system-icon hm-icon-mfg"><BlockOutlined /></span>
                <div className="hm-system-content"><div className="hm-system-title"><h3>制造运营中心</h3></div><p>设备、工序、产品档案与质量闭环</p><span className="hm-system-detail">对象搜索 / 产品追溯 / 异常处理</span></div>
                <span className="hm-system-action"><span>进入工作台</span><ArrowRightOutlined /></span>
              </Link>
              <Link className="hm-system-card" to="/dashboard" aria-label="进入 ERP 经营管理">
                <span className="hm-system-icon hm-icon-erp"><DatabaseOutlined /></span>
                <div className="hm-system-content">
                  <div className="hm-system-title"><h3>ERP <span>经营管理</span></h3></div>
                  <p>采购、生产订单与物料管理</p><span className="hm-system-detail">采购协同 / 生产计划 / 库存台账</span>
                </div>
                <span className="hm-system-action"><span>进入系统</span><ArrowRightOutlined /></span>
              </Link>
              <Link className="hm-system-card" to="/wms/dashboard" aria-label="进入 WMS 仓储管理">
                <span className="hm-system-icon hm-icon-wms"><ScanOutlined /></span>
                <div className="hm-system-content">
                  <div className="hm-system-title"><h3>WMS <span>仓储管理</span></h3></div>
                  <p>从扫码入库到出库交付</p><span className="hm-system-detail">出入库 / 库存盘点 / 调拨审批</span>
                </div>
                <span className="hm-system-action"><span>进入系统</span><ArrowRightOutlined /></span>
              </Link>
              {MES_URL ? (
                <a className="hm-system-card" href={MES_URL} target="_blank" rel="noopener noreferrer" aria-label="打开鸿云 MES 生产执行，新标签页">
                  <span className="hm-system-icon hm-icon-mes"><ApartmentOutlined /></span>
                  <div className="hm-system-content">
                    <div className="hm-system-title"><h3>MES <span>生产执行</span></h3><span className="hm-network-tag">公司内网</span></div>
                    <p>进入鸿云 MES 生产系统</p><span className="hm-system-detail">企业号 Htgx<span className="hm-detail-dot">·</span>新标签页打开</span>
                  </div>
                  <span className="hm-system-action"><span>打开 MES</span><ExportOutlined /></span>
                </a>
              ) : (
                <Link className="hm-system-card" to="/tour?station=GT-05" aria-label="查看鸿云 MES 生产执行在线导览">
                  <span className="hm-system-icon hm-icon-mes"><ApartmentOutlined /></span>
                  <div className="hm-system-content">
                    <div className="hm-system-title"><h3>MES <span>生产执行</span></h3><span className="hm-network-tag">公司内网</span></div>
                    <p>鸿云 MES 现场执行与防错</p><span className="hm-system-detail">企业号 Htgx<span className="hm-detail-dot">·</span>公司受控内网部署</span>
                  </div>
                  <span className="hm-system-action"><span>查看内网导览</span><ArrowRightOutlined /></span>
                </Link>
              )}
              <Link className="hm-system-card" to="/monitoring" aria-label="进入视频监控">
                <span className="hm-system-icon hm-icon-monitor"><VideoCameraOutlined /></span>
                <div className="hm-system-content">
                  <div className="hm-system-title"><h3>视频监控</h3><span className="hm-network-tag">入口预留</span></div>
                  <p>连接监控平台与录像机</p><span className="hm-system-detail">网页登录 / 原系统账号</span>
                </div>
                <span className="hm-system-action"><span>查看入口</span><ArrowRightOutlined /></span>
              </Link>
            </nav>
          </section>
          <section className="hm-factory-section" aria-labelledby="hm-factory-section-title">
            <div className="hm-section-heading"><h2 id="hm-factory-section-title">三维生产基地</h2><span>空间与产线</span></div>
            <a className="hm-factory-card" href={FACTORY_URL} target="_blank" rel="noopener noreferrer" aria-label="探索汇铭生产基地三维场景，新标签页">
              <div className="hm-factory-image"><img src={assetUrl('/portal/factory-smt.png')} alt="汇铭生产基地三维模型中的 SMT 产线通道" /><span className="hm-scene-tag"><BlockOutlined /> 三维场景预览</span></div>
              <div className="hm-factory-content">
                <div className="hm-factory-heading"><h3>走进汇铭生产基地</h3><ExportOutlined /></div>
                <p>浏览厂区空间，探索产线与设备。</p>
                <div className="hm-factory-bottom"><span>厂区漫游<span> / </span>产线展示<span> / </span>设备浏览</span><span className="hm-factory-button">进入三维工厂 <ArrowRightOutlined /></span></div>
              </div>
            </a>
          </section>
        </div>
        <footer className="hm-footer"><span>汇铭智造平台<span className="hm-footer-divider">/</span>统一应用入口</span><span>鸿云 MES 需在公司内网环境下访问</span></footer>
      </main>
    </div>
  )
}
