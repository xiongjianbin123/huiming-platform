export type Insight = { id: string; title: string; value: string; unit: string; tone: 'attention' | 'neutral'; summary: string; basis: string; action: string; href: string }
type Fields = Record<string, unknown>
const count = (value: unknown) => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null
const item = (id: string, title: string, value: number | null, unit: string, summary: string, basis: string, action: string, href: string, attention = false): Insight => ({ id, title, value: value === null ? '—' : value.toLocaleString('zh-CN'), unit, tone: attention ? 'attention' : 'neutral', summary: value === null ? '统计字段尚不可用，请进入原工作台核对。' : summary, basis, action, href })

export function erpInsights(stats: Fields): Insight[] {
  const purchase = count(stats.pending_purchase_requests), shortage = count(stats.low_stock_materials), dispatch = count(stats.pending_dispatches), active = count(stats.active_production_orders)
  return [
    item('erp-stock', '可用库存待核查', shortage, '条', '查看可用库存不大于 0 的记录，再结合具体订单判断影响。', 'ERP 即时库存中，可用库存 ≤ 0 的记录数。该统计不包含订单需求，不能直接判断某订单缺料。', '核对库存', '/inventory/current', (shortage ?? 0) > 0),
    item('erp-purchase', '采购草稿待核对', purchase, '份', '先核对需求有效性和重复申请，再进入原单据处理。', '采购申请单据状态＝草稿。草稿不等同于已发起审批，也没有依据认定逾期。', '查看采购申请', '/purchase/requests', (purchase ?? 0) > 0),
    item('erp-dispatch', '发运草稿待核对', dispatch, '份', '核对发运对象与实际交付凭据，明确下一步安排。', '出库单据状态＝草稿。仅反映单据状态，未推断交付日期或客户承诺。', '查看出库单', '/inventory/dispatches', (dispatch ?? 0) > 0),
    item('erp-production', '在制订单持续跟进', active, '份', '沿原订单查看生产安排、领料和工序进展。', '生产订单的生产状态＝生产中。此数字不代表实时设备产量或工序完成度。', '跟进生产订单', '/production/orders'),
  ].sort((a, b) => Number(b.tone === 'attention') - Number(a.tone === 'attention'))
}

export function wmsInsights(overview: Fields): Insight[] {
  const low = count(overview.lowStockCount), high = count(overview.highStockCount)
  const raw = overview.warehouses
  const validWarehouses = Array.isArray(raw) && raw.every(w => w && typeof w === 'object' && count(w.quantity) !== null && typeof w.value === 'number' && Number.isFinite(w.value))
  const zeroValue = validWarehouses ? raw.filter(w => w.quantity > 0 && w.value === 0).length : null
  return [
    item('wms-low', '低库存阈值核对', low, '条', low === 0 ? '当前数量库存未触发已配置的低库存阈值，可继续核查配置覆盖。' : '核对具体物料、仓库和阈值，再判断补货需求。', '启用仓库的库存账记录中，最小库存 > 0 且数量 ≤ 最小库存；序列号身份明细不另加数量，未配置阈值不代表安全。', '查看库存预警', '/wms/inventory?alert_only=true&active_only=true', (low ?? 0) > 0),
    item('wms-high', '超储阈值核对', high, '条', high === 0 ? '当前数量库存未触发已配置的最高库存阈值。' : '结合后续需求、库位和实际占用，核查超储记录。', '启用仓库的库存账记录中，最高库存已配置且数量 ≥ 最高库存。与低库存统计分别计数，同一条记录可能同时满足配置条件。', '查看库存预警', '/wms/inventory?alert_only=true&active_only=true', (high ?? 0) > 0),
    item('wms-value', '有数量、零金额仓库', zeroValue, '处', '查看物料价格与数量来源，确认库存计价是否符合实际。', '启用仓库中，汇总在库数量 > 0 且汇总金额＝0 的仓库数。金额按现有单价汇总；零金额不自动判定为缺价或损失。', '核对物料价格', '/wms/products', (zeroValue ?? 0) > 0),
  ].sort((a, b) => Number(b.tone === 'attention') - Number(a.tone === 'attention'))
}

export function manufacturingInsights(overview: Fields): Insight[] {
  const issues = count(overview.open_issues), units = count(overview.units)
  return [
    item('mf-quality', '质量异常跟进', issues, '项', issues === 0 ? '当前总览未记录待处理异常，持续积累检验与过程依据。' : '沿异常对象查看调查、处置与复检依据。', '制造总览返回的待处理质量异常数量。没有异常记录不等于已检验合格。', '查看质量异常', '/manufacturing?section=issues', (issues ?? 0) > 0),
    item('mf-trace', units === 0 ? '建立第一份过程档案' : '过程档案持续积累', units, '份', units === 0 ? '从一件实际产品的身份和批准路线开始，连接物料、工序与检验。' : '沿单件身份查阅工序、检验和返工历史，核对证据完整性。', '制造系统已登记的产品过程档案数量。公开数据与业务演练不计入该统计。', '进入产品追溯', '/manufacturing?section=trace'),
    { id: 'mf-signals', title: '设备状态来源核对', value: '待核对', unit: '', tone: 'neutral', summary: '沿设备原编号检查采集来源、时间和数据质量。', basis: '总览接口未提供设备逐台的实时状态证据；需要进入设备状态工作台核对，不能从台账数或动画推断在线数量。', action: '核对设备状态', href: '/manufacturing?section=signals' },
  ]
}
