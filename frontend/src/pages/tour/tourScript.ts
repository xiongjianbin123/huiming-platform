import rawChapters from './tourChapters.json'

export type TourActId = 'platform' | 'factory' | 'products'

export interface TourHotspot {
  id: string
  label: string
  detail: string
  liveSpeechText: string
}

export interface TourMetric {
  label: string
  value: string
}

export interface FactoryEmbedCommand {
  action: 'overview' | 'fly' | 'equipment' | 'studio' | 'atmosphere'
  atmosphere?: 'exhibition' | 'cleanroom' | 'twilight'
  position?: [number, number, number]
  target?: [number, number, number]
  shellCutaway?: boolean
  equipmentId?: string
}

export interface GlobalTourChapter {
  id: string
  order: number
  act: TourActId
  actLabel: string
  name: string
  kicker: string
  summary: string
  narration: string
  highlightModule?: 'overview' | 'manufacturing' | 'erp' | 'wms' | 'mes'
  targetRoute?: string
  factoryCommand?: FactoryEmbedCommand
  productSpotlight?: 'overview' | 'switches' | 'modules' | 'summary'
  productIds?: string[]
  metrics: TourMetric[]
  hotspots: TourHotspot[]
}

export const GLOBAL_TOUR_CHAPTERS: GlobalTourChapter[] = rawChapters as GlobalTourChapter[]

export interface XuanShowcaseItem {
  id: string
  model: string
  family: string
  name: string
  image: string
  intro: string
  tags: string[]
  group: 'switch' | 'module' | 'family'
}

export const XUAN_HIGHLIGHT_PRODUCTS: XuanShowcaseItem[] = [
  {
    id: 'HTXM-S2112',
    model: 'HTXM-S2112',
    family: '玄铭',
    name: '二层工业以太网交换机',
    image: '/tour-products/gs-xmgyytw1-1.png',
    intro: '面向电力通信与工业现场组网设计，高端口灵活性与毫秒级环网冗余倒换。',
    tags: ['端口灵活性', '端口冗余', '快速环网冗余倒换', '自适应接口'],
    group: 'switch',
  },
  {
    id: 'HTXM-S3128',
    model: 'HTXM-S3128',
    family: '玄铭',
    name: '三层工业以太网交换机',
    image: '/tour-products/gs-xmgyytw2-1.png',
    intro: '定位核心汇聚层，提供多模式运维、精细安全策略与高可靠三层环网传输。',
    tags: ['多模式管理支持', '多样的安全策略', '可靠的业务保证', '高效的环网性能'],
    group: 'switch',
  },
  {
    id: 'D-SM-DW-HTGX',
    model: 'D-SM-DW-HTGX',
    family: '玄铭',
    name: '双模通信模块（单相电能表）',
    image: '/tour-products/gs-xmzbtxmz-1-1.png',
    intro: '载波 + 微功率无线双模融合，专为单相智能电表高密度贴装打造。',
    tags: ['双模通信', 'OFDM技术', '高集成度', '高速率'],
    group: 'module',
  },
  {
    id: 'T-SM-DW-HTGX',
    model: 'T-SM-DW-HTGX',
    family: '玄铭',
    name: '双模通信模块（三相电能表）',
    image: '/tour-products/gs-xmzbtxmz-2-1.png',
    intro: '适配三相电能表高频采集与抗干扰通信需求，保障台区数据实时回传。',
    tags: ['双模通信', 'OFDM技术', '高集成度', '高速率'],
    group: 'module',
  },
  {
    id: 'JBD-SM-DW-HTGX',
    model: 'JBD-SM-DW-HTGX',
    family: '玄铭',
    name: '双模通信模块（集中器）',
    image: '/tour-products/gs-xmzbtxmz-3-1.png',
    intro: '台区集中器本地高速路由汇聚模组，统筹下行双模节点并行稳定通信。',
    tags: ['双模通信', 'OFDM技术', '高集成度', '高速率'],
    group: 'module',
  },
  {
    id: 'ZC-SM-DW-HTGX',
    model: 'ZC-SM-DW-HTGX',
    family: '玄铭',
    name: 'II型采集器（双模通信方案）',
    image: '/tour-products/gs-xmzbtxmz-4-1.png',
    intro: '支持自动融合组网与有线/无线双通道互补，显著提升复杂现场上线率。',
    tags: ['双模通信', '自动融合组网', '高集成度', '高速率'],
    group: 'module',
  },
  {
    id: 'XQ-FHZD-01',
    model: 'XQ-FHZD-01',
    family: '玄锜',
    name: '负荷管理终端 / 能源网关家族',
    image: '/tour-products/gs-xuanqi-1.png',
    intro: '覆盖负荷管理、营配融合、配变监测与智慧能源网关（玄锜全系代表）。',
    tags: ['负荷控制', '智慧能源', '配变监测', '营配融合'],
    group: 'family',
  },
  {
    id: 'XL-SEN-WS01',
    model: 'XL-SEN-WS01',
    family: '玄缡',
    name: '工业环境多维感知终端家族',
    image: '/tour-products/gs-xuanli-device9.png',
    intro: '集成温湿度、水浸、烟雾、SF6、局放、位移等 12 款精密感知终端。',
    tags: ['温湿度/水浸', 'SF6/氧气监测', '电缆测温', '变压器振动'],
    group: 'family',
  },
]

export const XUAN_SERIES_MATRIX = [
  { family: '玄铭', count: 7, focus: '工业以太网交换机 · 双模通信模块 · 汇聚分流' },
  { family: '玄锜', count: 7, focus: '负荷管理终端 · 智慧能源网关 · 营配融合' },
  { family: '玄缡', count: 12, focus: '温湿度 · 电缆头测温 · SF6 · 水浸/烟雾/振动感知' },
  { family: '玄鲲', count: 4, focus: '分体 / 双屏 / 单屏智慧视频会议与高清摄像' },
  { family: '玄御', count: 4, focus: '授时保护装置 · 导航安全 · 侦测定位与链路防护' },
  { family: '玄宇', count: 5, focus: '输电线路 AI 视觉枪机 · 球机 · 云台监测系统' },
]

export function formatMmSs(totalSeconds: number): string {
  const safe = Math.max(0, Math.round(totalSeconds))
  const m = Math.floor(safe / 60)
  const s = safe % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export type SystemModuleKey = 'manufacturing' | 'erp' | 'wms' | 'mes'

export interface SystemPreviewTab {
  id: string
  label: string
  route: string
  screenshot?: string
  mesView?: 'feeder' | 'trace' | 'andon'
  caption: string
  highlights: string[]
  liveSpeechText: string
}

export interface SystemPreviewSpec {
  moduleKey: SystemModuleKey
  title: string
  badge: string
  external: boolean
  defaultRoute: string
  tabs: SystemPreviewTab[]
}

export const SYSTEM_PREVIEWS: Record<SystemModuleKey, SystemPreviewSpec> = {
  manufacturing: {
    moduleKey: 'manufacturing',
    title: '制造运营中心',
    badge: '系统 01 · 工程与质量协同中枢',
    external: false,
    defaultRoute: '/manufacturing?section=overview',
    tabs: [
      {
        id: 'mfg-overview',
        label: '工厂总览',
        route: '/manufacturing?section=overview',
        screenshot: '/tour-screens/mfg-overview.png',
        caption: '汇聚生产基地三维联动视口、运营洞察异常研判及首件/过程档案状态入口，一目了然掌握全厂制造运行态势。',
        highlights: ['三维基地映射联动', '运营洞察规则分析', '异常跟进与过程闭环'],
        liveSpeechText: '制造运营中心首页集成三维生产基地视图与运营洞察规则引擎，将质量异常跟进、首份过程档案建立与设备来源核对统一收敛至同一工作台。',
      },
      {
        id: 'mfg-equipment',
        label: '设备档案',
        route: '/manufacturing?section=equipment',
        screenshot: '/tour-screens/mfg-equipment.png',
        caption: '完整沉淀小洲云基地 76 台生产与实验装备台账、校准周期、维保记录与工装治具绑定关系。',
        highlights: ['76 台台账装备档案', '计量校准与点检状态', '产线工位与三维定位绑定'],
        liveSpeechText: '在设备档案工作台，每台贴片机、印刷机、回流炉及实验室检测仪器均具备唯一编号、校准有效期、保养工单与所在产线位置映射。',
      },
      {
        id: 'mfg-trace',
        label: '产品追溯',
        route: '/manufacturing?section=trace',
        screenshot: '/tour-screens/mfg-trace.png',
        caption: '支持按单板序列号、批次或订单一键回溯原料谱系、首件检验凭证、过站测试数据与最终放行放行记录。',
        highlights: ['单板序列号全局检索', '正向用料与反向客诉追溯', '工艺版本与检验依据关联'],
        liveSpeechText: '通过产品追溯工作台输入任意成品序列号，即可调取该单板对应物料批次、各关键工序过站记录、检验实测结果与工艺版本依据，支撑可信交付。',
      },
    ],
  },
  erp: {
    moduleKey: 'erp',
    title: 'ERP 经营管理',
    badge: '系统 02 · 经营与供应链统筹',
    external: false,
    defaultRoute: '/dashboard',
    tabs: [
      {
        id: 'erp-dashboard',
        label: '经营概览',
        route: '/dashboard',
        screenshot: '/tour-screens/erp-dashboard.png',
        caption: '集中呈现需求预测、采购协同、生产计划、成品入库与交付发运五大业务流指标及待办异常洞察。',
        highlights: ['全链运营洞察预警', '采购草稿与在制订单追踪', '即时库存与收发汇总'],
        liveSpeechText: 'ERP 经营工作台实时汇总销售预测、采购执行、在制生产订单与库存记录，通过规则洞察提前识别物料缺口与待核对发运草稿。',
      },
      {
        id: 'erp-orders',
        label: '生产订单',
        route: '/production/orders',
        screenshot: '/tour-screens/erp-orders.png',
        caption: '统筹工单排产优先级、自动执行共享物料齐套核验，直接联动生产领料单、工序计划与完工入库。',
        highlights: ['共享物料缺口对比', '工单排产优先顺序调整', '齐套率自动核算'],
        liveSpeechText: '生产订单模块在下达排产前自动对比多张订单间的共享物料缺口，辅助计划员科学排序发料，避免产线因局部缺料而切换停顿。',
      },
      {
        id: 'erp-bom',
        label: '产品 BOM',
        route: '/bom/list',
        screenshot: '/tour-screens/erp-bom.png',
        caption: '精细维护玄系列整机与 PCBA 多层级物料清单、标准用量及替代料关系，作为采购算料与制造防错的唯一基准。',
        highlights: ['多级 BOM 结构清单', '标准用量与损耗基准', '联动采购与领料校验'],
        liveSpeechText: '产品 BOM 是 ERP 与现场执行的共同基准，准确定义每一块玄系列通信主板所需的元器件型号、封装规格与单板用量。',
      },
    ],
  },
  wms: {
    moduleKey: 'wms',
    title: 'WMS 仓储管理',
    badge: '系统 03 · 精密电子仓储管控',
    external: false,
    defaultRoute: '/wms/dashboard',
    tabs: [
      {
        id: 'wms-dashboard',
        label: '仓储看板',
        route: '/wms/dashboard',
        screenshot: '/tour-screens/wms-dashboard.png',
        caption: '实时汇总全仓库存估值、在库物料品类数、多仓分布及低库存/超储/零金额预警，守护账实一致。',
        highlights: ['多仓库存实时看板', '低/超储阈值自动监控', '扫码作业快捷入口'],
        liveSpeechText: 'WMS 数据看板全天候展示已启用仓库的库存估值、物料种类与库龄风险，同时为仓管人员提供扫码入库、出库、调拨与盘点的一站式作业导航。',
      },
      {
        id: 'wms-inbound',
        label: '扫码入库',
        route: '/wms/inbound',
        screenshot: '/tour-screens/wms-inbound.png',
        caption: '支持来料扫码建档、工厂设备入库登记及历史批次检索，确保元器件从进门第一步即进入序列号受控状态。',
        highlights: ['采购与成品扫码收货', '唯一条码与批次绑定', '完整入库历史台账'],
        liveSpeechText: '来料收货时通过扫码入库工作台绑定供应商批次与内部条码，自动沉淀入库历史并同步刷新对应仓位余量，从源头杜绝错料入线。',
      },
      {
        id: 'wms-inventory',
        label: '库存查询',
        route: '/wms/inventory',
        screenshot: '/tour-screens/wms-inventory.png',
        caption: '打通 ERP 与 WMS 双账联动对账，按库位、物料分类及状态多维检索现存数量与可用余量。',
        highlights: ['ERP / WMS 双账对账', '分仓分库位精确检索', '调拨/呆滞/核销分级审批'],
        liveSpeechText: '库存查询界面提供分仓实时台账与 ERP 账务对账差异核查，配合调拨单与呆滞报废分级审批链，确保精密器件流转清晰可控。',
      },
    ],
  },
  mes: {
    moduleKey: 'mes',
    title: '鸿云 MES 生产执行',
    badge: '系统 04 · 受控内网 · 企业号 Htgx',
    external: true,
    defaultRoute: '',
    tabs: [
      {
        id: 'mes-feeder',
        label: '上料防错校验',
        route: '',
        mesView: 'feeder',
        caption: '【公司内网核心视图 · 企业号 Htgx】SMT 贴片机台飞达料站与 BOM/唯一物料卷盘扫码绑定，错料即时声光互锁停机。',
        highlights: ['飞达站位扫码防错', '物料替代规则实时校验', '首件与换料自动互锁'],
        liveSpeechText: '在受控内网运行的鸿云 MES 中，上料防错模块强制核对料站编号、元件料号与盘料条码，任何不匹配都会在毫秒内触发互锁报警，彻底杜绝上错料。',
      },
      {
        id: 'mes-trace',
        label: '工序过站追溯',
        route: '',
        mesView: 'trace',
        caption: '【公司内网核心视图 · 企业号 Htgx】记录每一块 PCB 单板从印刷、SPI、贴片、回流、AOI 到老化测试的完整过站节拍与判定结果。',
        highlights: ['严格工序路由防跳站', '机台实测数据自动采集', '单板不良闭环维修登记'],
        liveSpeechText: '鸿云 MES 对每块单板实行严格过站校验：前道 SPI 或 AOI 未判定合格的单板，下道工位系统自动拒绝录入，确保不合格品无法跨越工序流出。',
      },
      {
        id: 'mes-andon',
        label: '产线安灯与 OEE',
        route: '',
        mesView: 'andon',
        caption: '【公司内网核心视图 · 企业号 Htgx】实时呈现双线 SMT 工单达成率、一次通过率 FPY 与现场品质/设备安灯协同响应状态。',
        highlights: ['双线 SMT 节拍与 OEE', '工单完工与一次良率监控', '安灯异常分级推送'],
        liveSpeechText: '产线看板实时汇集双线 SMT 的设备综合效率 OEE、一次通过率以及现场安灯呼叫状态，让工程与品保团队第一时间响应并消除产线瓶颈。',
      },
    ],
  },
}

export const MES_WORKBENCH_DATA = {
  enterpriseCode: 'Htgx',
  feederChecks: [
    { line: 'SMT-01', machine: '雅马哈 YS12', slot: 'F-012L', partCode: 'IC-OFDM-DW28', reelBarcode: 'RL-2612-00841', status: '校验通过', time: '09:14:22' },
    { line: 'SMT-01', machine: '雅马哈 YS12', slot: 'F-018R', partCode: 'CAP-0402-100NF', reelBarcode: 'RL-2612-00912', status: '校验通过', time: '09:16:05' },
    { line: 'SMT-02', machine: '高速贴片机 #2', slot: 'F-004L', partCode: 'PHY-ETH-88E1512', reelBarcode: 'RL-2612-00779', status: '校验通过', time: '09:18:40' },
    { line: 'SMT-02', machine: '多功能泛用机', slot: 'TRAY-03', partCode: 'CONN-RJ45-IND8', reelBarcode: 'RL-2612-00895', status: '首件复核完成', time: '09:20:11' },
  ],
  routeSteps: [
    { step: '01 锡膏印刷', equipment: '德森 Classic1008', sn: 'HTXM-2612-04819', cycle: '14.2s', result: 'PASS' },
    { step: '02 3D SPI', equipment: '在线 3D 锡膏检测仪', sn: 'HTXM-2612-04819', cycle: '12.8s', result: 'PASS (体积 102%)' },
    { step: '03 高速/泛用贴片', equipment: '雅马哈 YS12 + 泛用机', sn: 'HTXM-2612-04819', cycle: '38.5s', result: 'PASS' },
    { step: '04 十温区回流', equipment: 'HELLER 1809EXL', sn: 'HTXM-2612-04819', cycle: '285s', result: 'PASS (峰值 249°C)' },
    { step: '05 炉后 2D AOI', equipment: '易科讯光学 AOI', sn: 'HTXM-2612-04819', cycle: '16.4s', result: 'PASS' },
    { step: '06 西翼老化/功能', equipment: '高温老化 + 耐压/通信台', sn: 'HTXM-2612-04819', cycle: '48h 抽批 / 全检', result: 'PASS · 待放行' },
  ],
  lineKpis: [
    { label: 'SMT-01 主力批量线 OEE', value: '88.6%', note: '当前工单：双模模块 D-SM-DW' },
    { label: 'SMT-02 柔性打样线 OEE', value: '84.2%', note: '当前工单：HTXM-S2112 主控板' },
    { label: '产线一次通过率 (FPY)', value: '99.14%', note: 'SPI + AOI 双闭环拦截' },
    { label: '安灯待处理告警', value: '0 项', note: '设备/品保全线绿灯受控' },
  ],
}
