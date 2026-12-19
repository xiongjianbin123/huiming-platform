import ErpFlowBoard from '../../components/experience/ErpFlowBoard'
import OperationsBrief from '../../components/experience/OperationsBrief'
import { erpInsights } from '../../components/experience/insightRules'
import { lazy, Suspense } from 'react'
import SuiteHeader from '../../components/experience/SuiteHeader'
const OperationsExperience = lazy(() => import('../../components/experience/OperationsExperience'))
import { useEffect, useState } from 'react'
import { Row, Col, Card, Statistic, Progress, Alert, Button, Spin } from 'antd'
import {
  FileTextOutlined,
  InboxOutlined,
  ShoppingCartOutlined,
} from '@ant-design/icons'
import { dashboardApi } from '../../api/modules'
import PageContainer from '../../components/common/PageContainer'

export default function Dashboard() {
  const [stats, setStats] = useState<Record<string, number | null>>({})
  const [flow, setFlow] = useState<Record<string, Record<string, number>>>({})

  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [readAt, setReadAt] = useState<string>()
  useEffect(() => {
    let active = true
    Promise.all([dashboardApi.stats(), dashboardApi.flowSummary()]).then(([s, f]) => {
      if (active) { setStats(s.data); setFlow(f.data); setReadAt(new Date().toISOString()) }
    }).catch(() => { if (active) setFailed(true) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [refresh])


  const kpis = [
    { title: '需求预测单', value: stats.total_forecasts, icon: <FileTextOutlined />, color: '#15392f' },
    { title: '库存记录', value: stats.total_inventory_items, icon: <InboxOutlined />, color: '#0b7d67' },
    { title: '采购入库单', value: stats.total_purchase_receipts, icon: <ShoppingCartOutlined />, color: '#215e49' },
  ]


  const totalOrders = stats.total_production_orders, completedOrders = stats.completed_production_orders
  const completionValid = typeof totalOrders === 'number' && Number.isSafeInteger(totalOrders) && totalOrders > 0 && typeof completedOrders === 'number' && Number.isSafeInteger(completedOrders) && completedOrders >= 0 && completedOrders <= totalOrders

  return (
    <PageContainer title="经营工作台" breadcrumb={['ERP', '经营工作台']}>
      <SuiteHeader system="ERP" />
      <div className="hm-live-section-label">业务数据 · 当前系统记录</div>
      {failed ? <Alert type="error" title="经营数据暂时无法读取" description="恢复连接后重新读取，场景与资料仍可浏览。" action={<Button onClick={() => { setFailed(false); setLoading(true); setStats({}); setFlow({}); setRefresh(v => v + 1) }}>重新读取</Button>} /> : loading ? <Spin description="正在读取经营数据"><div style={{ height: 160 }} /></Spin> : <>
      <OperationsBrief items={erpInsights(stats)} readAt={readAt} onRefresh={() => { setLoading(true); setStats({}); setFlow({}); setRefresh(v => v + 1) }} />
      <Row gutter={[16, 16]} style={{ marginBottom: 18 }}>
        {kpis.map((k) => (
          <Col key={k.title} xs={24} sm={8} lg={8} xl={8}>
            <Card className="hm-erp-kpi-card">
              <div className="hm-erp-kpi-inner">
                <Statistic
                  title={k.title}
                  value={k.value ?? '-'}
                  styles={{ content: { color: k.color, fontSize: 28, fontWeight: 650, fontVariantNumeric: 'tabular-nums' } }}
                />
                <div className="hm-erp-kpi-icon" aria-hidden="true">{k.icon}</div>
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24}>
          <ErpFlowBoard flow={flow} />
        </Col>
        <Col xs={24}>
          <Card title="生产订单完成情况">
            <div className="hm-erp-completion">
              {completionValid ? <Progress
                type="circle"
                percent={Math.round(completedOrders! / totalOrders! * 100)}
                strokeColor={{ '0%': '#164436', '100%': '#14a388' }}
                railColor="#e6efe9"
                size={104}
              /> : <p style={{ color: '#607365', margin: 0 }}>{totalOrders === 0 ? '尚无生产订单' : '完成数量待核查'}</p>}
              <div className="hm-erp-completion-meta">
                {completionValid && <h4>已完成 {completedOrders} / 全部 {totalOrders} 单</h4>}
                <p>按全部已登记订单状态统计，未按产量或交期加权。</p>
              </div>
            </div>
          </Card>
        </Col>
      </Row>
      </>}
      <Suspense fallback={<p>正在加载场景与资料…</p>}><OperationsExperience system="ERP" /></Suspense>
    </PageContainer>
  )
}
