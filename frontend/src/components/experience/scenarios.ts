export type ExperienceSystem = 'ERP' | 'WMS' | '制造'
export const productReferences = [
  {
    "id": "XQ-FHZD-01",
    "name": "负荷管理终端"
  },
  {
    "id": "D-SM-DW-HTGX",
    "name": "双模通信模块"
  },
  {
    "id": "XL-SEN-WS01",
    "name": "温湿度感知终端"
  },
  {
    "id": "T-SM-DW-HTGX",
    "name": "双模通信模块（三相电能表）"
  },
  {
    "id": "JBD-SM-DW-HTGX",
    "name": "双模通信模块（集中器）"
  },
  {
    "id": "ZC-SM-DW-HTGX",
    "name": "II型采集器（双模通信方案）"
  },
  {
    "id": "HTXM-S2112",
    "name": "二层工业以太网交换机"
  },
  {
    "id": "HTXM-S3128",
    "name": "三层工业以太网交换"
  },
  {
    "id": "XUAN-XUANQI-FHGLFZZZ",
    "name": "负荷管理分支装置"
  },
  {
    "id": "CU-HTGX-2400",
    "name": "营配融合终端"
  },
  {
    "id": "HTWG-2000-SZ",
    "name": "三相智慧能源网关"
  },
  {
    "id": "XQ-PBJC-P100",
    "name": "配变监测终端"
  },
  {
    "id": "XQ-DYJC-01",
    "name": "低压集抄集中器"
  },
  {
    "id": "XK-S5",
    "name": "分体式视频会议终端"
  },
  {
    "id": "XK-I55D",
    "name": "一体式双屏视频会议终端"
  },
  {
    "id": "XK-I55S",
    "name": "一体式单屏视频会议终端"
  },
  {
    "id": "XK-C12",
    "name": "高清摄像机"
  },
  {
    "id": "HTGX-XY-001",
    "name": "导航诱骗"
  },
  {
    "id": "HTGX-XY-003",
    "name": "链路压制"
  },
  {
    "id": "HTGX-XY-004",
    "name": "授时保护装置"
  },
  {
    "id": "HTGX-XY-005",
    "name": "侦测定位"
  },
  {
    "id": "XUAN-XUANYU1-AISXJ-DEVICE1",
    "name": "输电线路图像视频监测固定枪机"
  },
  {
    "id": "XUAN-XUANYU1-AISXJ-DEVICE2",
    "name": "输电线路图像视频监测智能型球机"
  },
  {
    "id": "XUAN-XUANYU1-AISXJ-DEVICE3",
    "name": "网络摄像机"
  },
  {
    "id": "XUAN-XUANYU1-AISXJ-DEVICE4",
    "name": "云台摄像机"
  },
  {
    "id": "XUAN-XUANYU1-AISXJ-DEVICE5",
    "name": "智能球型摄像机"
  },
  {
    "id": "XL-SEN-CY01",
    "name": "臭氧感知终端"
  },
  {
    "id": "XL-SEN-MJ01",
    "name": "门禁感知终端"
  },
  {
    "id": "XL-SEN-RFT01",
    "name": "电缆头温度感知终端"
  },
  {
    "id": "XL-SEN-SF601",
    "name": "六氟化硫感知终端"
  },
  {
    "id": "XL-SEN-SJ01",
    "name": "水浸感知终端"
  },
  {
    "id": "XL-SEN-SW01",
    "name": "水位感知终端"
  },
  {
    "id": "XL-SEN-WY01",
    "name": "边坡位移感知终端"
  },
  {
    "id": "XL-SEN-YQ01",
    "name": "氧气感知终端"
  },
  {
    "id": "XL-SEN-YW01",
    "name": "烟雾感知终端"
  },
  {
    "id": "XL-SEN-ZD01",
    "name": "变压器振动感知终端"
  },
  {
    "id": "XL-SEN-ZY01",
    "name": "噪音感知终端"
  },
  {
    "id": "XUAN-PRODUCT-XUANQI",
    "name": "云网融合智能边缘网关"
  },
  {
    "id": "XUAN-PRODUCT-XUANYI",
    "name": "汇聚分流设备"
  }
]
export const scenarios = [
  { id: 'kit', title: '订单齐套与采购', system: 'ERP', product: 0, summary: '从需求数量出发，识别可用物料与采购缺口。', steps: ['需求确认', 'BOM 核对', '库存占用', '缺料分析', '采购补齐', '计划下达'], advice: '先核对 BOM 版本和已有占用，再确认缺料采购量。', route: '/production/orders', resources: ['erpnext', 'oca-purchase'] },
  { id: 'delivery', title: '订单到交付', system: 'ERP', product: 1, summary: '连接计划、领料、制造、入库与交付凭据。', steps: ['订单建档', '物料准备', '生产领料', '过程检验', '成品入库', '发运核对'], advice: '交付前核对单件记录、检验范围与实际放行凭据。', route: '/inventory/dispatches', resources: ['erpnext', 'oca-mrp'] },
  { id: 'receiving', title: '收货与上架', system: 'WMS', product: 2, summary: '通过包装、批次与库位，理解每一次物料流转。', steps: ['到货核对', '批次登记', '待检暂存', '检验核对', '扫码上架', '库存可查'], advice: '先确认收货和检验记录，再按实际库位登记可用库存。', route: '/wms/inbound', resources: ['oca-stock', 'oca-barcode'] },
  { id: 'picking', title: '领料与复核', system: 'WMS', product: 0, summary: '检查可用数量，按物料、批次与库位组织拣货。', steps: ['领料需求', '占用核对', '批次选择', '库位拣货', '扫码复核', '出库留痕'], advice: '拣货数量受可用库存约束，隔离数量不计入可用数。', route: '/wms/outbound', resources: ['oca-stock', 'oca-barcode'] },
  { id: 'smt', title: 'SMT 过程追踪', system: '制造', product: 1, summary: '沿原基地工序编号，串起板卡制造的过程证据。', steps: ['上板机操作', '印刷机操作', 'SPI 锡膏检测', '贴片机操作', '回流焊炉操作', 'AOI 检查仪操作'], processIds: ['H-SOP-01', 'H-SOP-02', 'H-SOP-11', 'H-SOP-03', 'H-SOP-04', 'H-SOP-05'], advice: '此处展示工序目录的演练顺序；产品正式路线需引用批准版本。', route: '/manufacturing?section=processes', resources: ['opc', 'sparkplug'] },
  { id: 'quality', title: '检验异常闭环', system: '制造', product: 0, summary: '从异常发现到独立复核，保留每次处理的依据。', steps: ['检验记录', '异常隔离', '原因调查', '返工记录', '复测证据', '独立核验'], advice: '保留原失败记录，复测结果与独立核验共同支持后续处理。', route: '/manufacturing?section=quality', resources: ['opencv', 'secom'] },
]

// Intentionally synthetic, never imported into ERP/WMS or treated as an approved BOM.
export const demoMaterials = [
  { id: 'DEMO-PCB', name: '演练板卡', unit: '片', perUnit: 1, stock: 100, reserved: 20, held: 0, bin: '示例 A-01' },
  { id: 'DEMO-COM', name: '演练通信组件', unit: '件', perUnit: 1, stock: 75, reserved: 10, held: 5, bin: '示例 A-02' },
  { id: 'DEMO-CASE', name: '演练壳体', unit: '套', perUnit: 1, stock: 180, reserved: 10, held: 10, bin: '示例 B-01' },
  { id: 'DEMO-FIX', name: '演练紧固件', unit: '件', perUnit: 4, stock: 420, reserved: 40, held: 0, bin: '示例 B-02' },
]
export const stepGuides: Record<string, string[]> = {
  kit: ['核对产品型号、需求数量和约定交期，避免按过期需求安排采购。', '核对产品配置、BOM 修订与单位；下方清单仅用于演练计算。', '把已被其他任务占用、已隔离的数量从在库数中扣除。', '调整订单数量，观察缺口物料和可齐套台数如何变化。', '按差额组织采购申请，补齐数量仍需经收货与质量核对。', '核实实际物料、路线、设备和人员条件后，由有权限人员下达计划。'],
  delivery: ['将客户需求关联到产品配置和内部订单，明确交付对象。', '结合批准 BOM 与当前可用库存，检查任务的物料准备情况。', '核对领料凭证、批次、数量与实际接收人。', '按批准工序保存实际测量、检验范围与异常记录。', '核对完成品身份与原入库单据，保留序列号对应关系。', '汇总放行、包装与交付凭据，核对实际发运数量。'],
  receiving: ['核对供应商、送货凭证、物料编码和实收数量。', '按原标签建立批次与包装身份，保留到货依据。', '待检包装进入明确区域，尚未核对的数量不可当作已可用。', '引用适用检验依据和实际测量记录，保留核对人的结论。', '扫描实际包装与库位，确认物料、数量和放置位置。', '沿库存记录回看批次和原始入库凭据，核对账物一致。'],
  picking: ['依据实际生产任务，核对领用物料与需求数量。', '扣除占用和隔离量，防止重复安排同一份库存。', '检查选定批次的状态、包装与适用条件。', '按实际库位提取物料，保留包装和批次身份。', '逐项复核编码、批次和数量，差异先处理再继续。', '保留实际出库凭据与接收记录，形成可追溯流转。'],
  smt: ['沿 H-SOP-01 查看原上板工序，核对待生产板卡的身份。', '沿 H-SOP-02 核对印刷相关作业记录和适用工艺版本。', '沿 H-SOP-11 保存 SPI 检测记录；判断条件来自批准文件。', '沿 H-SOP-03 对应贴片作业，记录元器件批次和操作依据。', '沿 H-SOP-04 查看回流焊作业；炉温曲线需对应产品与批准工艺。', '沿 H-SOP-05 保存 AOI 检查结果，异常继续关联复核与返工记录。'],
  quality: ['保留原测量、单位、仪器与检验范围，让异常有可复核来源。', '明确被隔离的批次或单件，保留影响范围与隔离依据。', '对照物料、设备、工艺和操作记录形成待验证原因。', '冻结返工计划与适用对象，保留执行过程和原失败结果。', '按适用项目记录复测值和原报告，避免以备注代替测量。', '由独立核验人查看完整证据，形成有依据的处理决定。'],
}
export function calculateKit(quantity: number) {
  if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > 500) throw new Error('演练数量应为 1–500 的整数')
  const materials = demoMaterials.map(m => {
    const available = Math.max(0, m.stock - m.reserved - m.held)
    const required = m.perUnit * quantity
    return { ...m, available, required, shortage: Math.max(0, required - available) }
  })
  return { materials, quantity, readyUnits: Math.min(quantity, ...materials.map(m => Math.floor(m.available / m.perUnit))), missingKinds: materials.filter(m => m.shortage > 0).length }
}
