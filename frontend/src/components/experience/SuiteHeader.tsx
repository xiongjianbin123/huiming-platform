import { Link } from 'react-router-dom'
import type { ExperienceSystem } from './scenarios'
import './experience.css'

const content = {
  ERP: { title: '从需求到交付，连接每一步。', subtitle: '经营与计划', description: '掌握订单、采购与生产安排，让业务沿着同一条链路协同。', links: [['需求预测', '/forecast'], ['采购协同', '/purchase/requests'], ['生产计划', '/production/orders'], ['成品入库', '/inventory/finished-receipts'], ['交付发运', '/inventory/dispatches']] },
  WMS: { title: '每一件物料，都有清晰去向。', subtitle: '仓储与物流', description: '收货、存储、领用与盘点，在一处查看物料的流转。', links: [['扫码入库', '/wms/inbound'], ['库存查询', '/wms/inventory'], ['生产领料', '/wms/outbound'], ['仓间调拨', '/wms/transfer'], ['库存盘点', '/wms/stocktake']] },
  制造: { title: '让每一道工序，都有迹可循。', subtitle: '制造运营', description: '连接设备、产品与工序，沿原始记录理解制造过程。', links: [['设备档案', '/manufacturing?section=equipment'], ['工序目录', '/manufacturing?section=processes'], ['产品追溯', '/manufacturing?section=trace']] },
}
export default function SuiteHeader({ system }: { system: ExperienceSystem }) {
  const item = content[system]
  return <section className="hm-suite-header" aria-label={`${system} 工作台`}>
    <div className="hm-suite-title"><span>{item.subtitle}</span><h1>{item.title}</h1><p>{item.description}</p></div>
    <nav aria-label={`${system} 作业导航`}>{item.links.map(([label, to], i) => <Link key={to} to={to}><small>{String(i + 1).padStart(2, '0')}</small><strong>{label}</strong><span aria-hidden="true">↗</span></Link>)}</nav>
  </section>
}
