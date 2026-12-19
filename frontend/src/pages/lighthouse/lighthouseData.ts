import type { FactoryEmbedCommand } from '../tour/tourScript'

export type DataBasisTag = 'real-ledger' | 'demo-simulation' | 'public-sanitized'

export interface DataBasisMeta {
  tag: DataBasisTag
  label: string
  description: string
}

export const DATA_BOUNDARY_LEGEND: DataBasisMeta[] = [
  {
    tag: 'real-ledger',
    label: '实测/台账真实',
    description: '设备编号、品牌型号、76 台装备清单、11 道工序与小洲云 2F 平面尺度均来源于施工图纸与真实台账。',
  },
  {
    tag: 'demo-simulation',
    label: '流程推演样板',
    description: '单品 SN、异常拦截毫秒时序与工艺判定窗口为对外验厂演示样板，不冒充实时产线读数。',
  },
  {
    tag: 'public-sanitized',
    label: '公网受控脱敏',
    description: '公开访问已屏蔽订单金额、BOM 明细、数据库与企业内网地址；客户可凭正式授权在交付空间查验自身批次。',
  },
]

export interface GoldenThreadStage {
  id: string
  order: number
  stageTitle: string
  shortLabel: string
  systemOwner: 'WMS' | 'ERP + WMS' | 'MES' | '制造运营中心' | '西翼实验室'
  sopCode: string
  equipmentIds: string[]
  primaryEquipmentId?: string
  factoryCommand: FactoryEmbedCommand
  realLedgerSpec: string
  demoInspectionEvidence: string
  whyItBuildsTrust: string
  basis: DataBasisTag
  voiceText: string
}

export interface GoldenThreadProduct {
  id: 'HTXM-S2112' | 'HTXM-S3128' | 'D-SM-DW-HTGX'
  family: string
  name: string
  demoSn: string
  image: string
  tagline: string
  positioning: string
  stages: GoldenThreadStage[]
}

const SHARED_EARLY_STAGES = (productLabel: string): GoldenThreadStage[] => [
  {
    id: 'gt-stage-01',
    order: 1,
    stageTitle: 'BOM 齐套与条码发料防潮管控',
    shortLabel: 'BOM发料',
    systemOwner: 'ERP + WMS',
    sopCode: '前置管控',
    equipmentIds: ['SZ-PROD-030', 'SZ-PROD-026', 'SZ-PROD-029'],
    primaryEquipmentId: 'SZ-PROD-030',
    factoryCommand: {
      action: 'fly',
      atmosphere: 'cleanroom',
      position: [44.2, 6.2, 11.4],
      target: [39.5, 1.0, -3.5],
      shellCutaway: true,
    },
    realLedgerSpec: '恒温恒湿度干燥柜（20%-60%RH）、锡膏回温机与锡膏搅拌机（SZ-PROD-026/029/030）',
    demoInspectionEvidence: `${productLabel} 工单下达前 BOM 齐套率 100%；MSD 湿敏器件出柜计时启动，扫码绑定唯一料盘条码。`,
    whyItBuildsTrust: '在元器件上线之前就把缺料、混料与受潮虚焊风险彻底阻断在库房与治具间。',
    basis: 'real-ledger',
    voiceText: '第一步是前置齐套与防潮管控。工单排产前，ERP 自动核验 BOM 齐套率，WMS 通过序列号扫码发料；敏感器件存放在恒温恒湿干燥柜，锡膏严格执行回温与离心搅拌，守住焊接品质起点。',
  },
  {
    id: 'gt-stage-02',
    order: 2,
    stageTitle: '全自动锡膏印刷与 3D SPI 把关',
    shortLabel: '印刷+SPI',
    systemOwner: 'MES',
    sopCode: 'H-SOP-02 / 11',
    equipmentIds: ['SZ-PROD-002', 'SZ-PROD-019'],
    primaryEquipmentId: 'SZ-PROD-002',
    factoryCommand: {
      action: 'studio',
      equipmentId: 'SZ-PROD-002',
      atmosphere: 'exhibition',
    },
    realLedgerSpec: '德森 Classic1008 全自动锡膏印刷机（SZ-PROD-002）+ 在线 SPI 锡膏检测（SZ-PROD-019，台账待定位映射）',
    demoInspectionEvidence: '钢网对位精度管控 + 锡膏三维体积与高度偏差在线定量扫描（示例判定窗口：80%–130% 达标）。',
    whyItBuildsTrust: '业内 60% 以上焊点隐患源自印刷阶段，前置 3D SPI 将少锡、偏位与桥连拦在贴片之前。',
    basis: 'real-ledger',
    voiceText: '第二步进入德森 Classic1008 全自动锡膏印刷机与在线 SPI 检测。钢网精准印刷后，立即定量检测每个焊盘的锡膏高度与体积，在贴片前就把超过六成的潜在焊接隐患直接拦截。',
  },
  {
    id: 'gt-stage-03',
    order: 3,
    stageTitle: '高速/泛用精密贴片与上料防错',
    shortLabel: '贴片防错',
    systemOwner: 'MES',
    sopCode: 'H-SOP-03',
    equipmentIds: ['SZ-PROD-004', 'SZ-PROD-005', 'SZ-PROD-034'],
    primaryEquipmentId: 'SZ-PROD-004',
    factoryCommand: {
      action: 'studio',
      equipmentId: 'SZ-PROD-004',
      atmosphere: 'exhibition',
    },
    realLedgerSpec: '雅马哈 YS12 高速贴片机（SZ-PROD-004）+ 雅马哈 YS12 泛用贴片机（SZ-PROD-005）+ 专用飞达车（SZ-PROD-034）',
    demoInspectionEvidence: '鸿云 MES（企业号 Htgx）校验飞达站位 × 卷盘唯一条码，错料毫秒级声光互锁停机。',
    whyItBuildsTrust: '不依赖人工肉眼核对料盘，用系统互锁确保每一颗阻容、芯片与接口准确落位。',
    basis: 'real-ledger',
    voiceText: '第三步进入雅马哈 YS12 双机贴片组合。上料时通过公司内网鸿云 MES 强制校验飞达站位与卷盘条码，一旦不匹配即触发互锁停机，消除错料、漏贴与反贴隐患。',
  },
  {
    id: 'gt-stage-04',
    order: 4,
    stageTitle: '多温区无铅回流焊与炉温标定',
    shortLabel: '回流曲线',
    systemOwner: 'MES',
    sopCode: 'H-SOP-04',
    equipmentIds: ['SZ-PROD-007', 'SZ-PROD-027'],
    primaryEquipmentId: 'SZ-PROD-007',
    factoryCommand: {
      action: 'studio',
      equipmentId: 'SZ-PROD-007',
      atmosphere: 'exhibition',
    },
    realLedgerSpec: 'HELLER 1809EXL 多温区回流焊炉（4.65m，SZ-PROD-007）+ 炉温测试仪（SZ-PROD-027）',
    demoInspectionEvidence: 'SAC305 无铅参考温窗：预热缓升 → 峰值 245°C–255°C → 可控多级冷却，热电偶随板曲线存档。',
    whyItBuildsTrust: '美系标杆热工炉配合随板炉温测试仪标定，让每一批高密度板卡拥有均匀饱满的金相焊点。',
    basis: 'real-ledger',
    voiceText: '第四步驶入长达 4.65 米的 HELLER 1809EXL 多温区回流焊炉。工艺团队结合炉温测试仪定期随板标定温度曲线，锁定无铅焊接峰值与冷却斜率，保障焊点长期抗热震可靠性。',
  },
  {
    id: 'gt-stage-05',
    order: 5,
    stageTitle: '光学 AOI 与 X-Ray BGA 无损透视',
    shortLabel: 'AOI+XRay',
    systemOwner: '制造运营中心',
    sopCode: 'H-SOP-05',
    equipmentIds: ['SZ-PROD-009', 'SZ-PROD-031', 'SZ-PROD-022'],
    primaryEquipmentId: 'SZ-PROD-031',
    factoryCommand: {
      action: 'equipment',
      equipmentId: 'SZ-PROD-031',
      atmosphere: 'exhibition',
    },
    realLedgerSpec: '离线 2D AOI EKT-VT-680U（SZ-PROD-009）、波峰焊后 AOI（SZ-PROD-022）与离线 X-Ray（SZ-PROD-031）',
    demoInspectionEvidence: '全板元件极性/偏移/焊脚光学比对 + BGA 底部隐藏焊球空洞率无损透视复检。',
    whyItBuildsTrust: '明处靠光学 AOI 全检，暗处靠 X-Ray 透视，杜绝任何虚焊、冷焊或隐藏空洞蒙混过关。',
    basis: 'real-ledger',
    voiceText: '第五步为双重无损全检防线。炉后光学 AOI 逐一核验全板焊脚与极性，针对 BGA 与功率器件底部肉眼不可见的隐藏焊点，启用离线 X-Ray 透视检查，不放过任何隐蔽缺陷。',
  },
  {
    id: 'gt-stage-06',
    order: 6,
    stageTitle: 'DIP 波峰焊与选择性三防涂覆',
    shortLabel: '波峰+三防',
    systemOwner: 'MES',
    sopCode: 'H-SOP-06 / 07',
    equipmentIds: ['SZ-PROD-011', 'SZ-PROD-012', 'SZ-PROD-023'],
    primaryEquipmentId: 'SZ-PROD-023',
    factoryCommand: {
      action: 'equipment',
      equipmentId: 'SZ-PROD-023',
      atmosphere: 'exhibition',
    },
    realLedgerSpec: '插件线（SZ-PROD-011）、波峰焊（SZ-PROD-012）、自动三防涂覆线体（SZ-PROD-023）',
    demoInspectionEvidence: '工业级大功率接口波峰焊接 + 涂覆固化保护膜（避开接插件），防潮、防盐雾、防粉尘短路。',
    whyItBuildsTrust: '电力配电箱与户外工控现场长年高湿多尘，三防铠甲决定设备能否稳定服役多年。',
    basis: 'real-ledger',
    voiceText: '第六步完成通孔插件波峰焊与自动三防涂覆。系统精准避开接插件触点，在电路表面形成均匀固化保护膜，为长期部署于电力配电柜与户外严苛现场的产品提供防潮防盐雾铠甲。',
  },
]

const SHARED_FINAL_STAGE = (productLabel: string): GoldenThreadStage => ({
  id: 'gt-stage-08',
  order: 8,
  stageTitle: '独立放行审核与客户交付档案',
  shortLabel: '放行溯源',
  systemOwner: '制造运营中心',
  sopCode: '最终放行',
  equipmentIds: ['SZ-PROD-036', 'SZ-PROD-037', 'SZ-PROD-042'],
  primaryEquipmentId: 'SZ-PROD-037',
  factoryCommand: {
    action: 'fly',
    atmosphere: 'twilight',
    position: [33.5, 2.2, -3.93],
    target: [16.5, 1.35, -3.93],
    shellCutaway: false,
  },
  realLedgerSpec: 'ICT 在线测试（SZ-PROD-036）、FCT 功能测试（SZ-PROD-037）与全自动打包机 SCD-101A（SZ-PROD-042）',
  demoInspectionEvidence: `${productLabel} 汇总工艺/检验/老化全链证据后由独立质量岗签核放行，并映射至授权客户交付空间。`,
  whyItBuildsTrust: '编制与放行分离、一物一码归档，合作伙伴未来无需靠人工催单就能核验每批次质量凭据。',
  basis: 'demo-simulation',
  voiceText: '最后一步是独立放行与一码归档。通过 ICT、FCT 与西翼实验室全项检验后，由制造运营中心独立复核放行，完整证据链与客户交付空间打通，实现可随时核查的阳光化交付。',
})

export const GOLDEN_THREAD_PRODUCTS: GoldenThreadProduct[] = [
  {
    id: 'HTXM-S2112',
    family: '玄铭系列',
    name: '二层工业以太网交换机',
    demoSn: 'SN-DEMO-S2112-261201',
    image: '/tour-products/gs-xmgyytw1-1.png',
    tagline: '工业环网边缘接入核心 · 快速环网冗余倒换',
    positioning: '面向电力配网柜与严苛工业现场的二层接入交换机',
    stages: [
      ...SHARED_EARLY_STAGES('HTXM-S2112'),
      {
        id: 'gt-stage-07-sw',
        order: 7,
        stageTitle: '西翼电力级 EMC / 流量 / 安规与湿热验证',
        shortLabel: '西翼实验室',
        systemOwner: '西翼实验室',
        sopCode: 'H-SOP-09 / 型式与抽检',
        equipmentIds: ['SZ-INSP-052', 'SZ-INSP-067', 'SZ-INSP-048', 'SZ-INSP-050', 'SZ-INSP-046', 'SZ-INSP-066'],
        primaryEquipmentId: 'SZ-INSP-048',
        factoryCommand: {
          action: 'equipment',
          equipmentId: 'SZ-INSP-048',
          atmosphere: 'exhibition',
        },
        realLedgerSpec: '以太网流量测试仪 T3000A、网络功能仪 BigTao-220、雷击浪涌 SUR 700、阻尼振荡波 OWI T3、耐压仪 RK2672AM、恒温恒湿箱 QY-B-408B',
        demoInspectionEvidence: '模拟电力现场雷击浪涌、阻尼振荡波抗扰度、满口线速丢包率、耐压绝缘及高低温湿热循环筛选。',
        whyItBuildsTrust: '在同体量制造基地中罕见配齐电力级 EMC 抗扰与工业以太网吞吐测试矩阵，直接证明交换机硬核可靠度。',
        basis: 'real-ledger',
        voiceText: '第七步来到西翼专业实验室集群。针对工业交换机，我们配备了 T3000A 以太网流量仪、BigTao 网络测试仪、SUR 700 雷击浪涌、OWI T3 阻尼振荡波、RK2672AM 耐压仪及高低温湿热试验箱，把极端电力工况搬进出厂验证。',
      },
      SHARED_FINAL_STAGE('HTXM-S2112'),
    ],
  },
  {
    id: 'HTXM-S3128',
    family: '玄铭系列',
    name: '三层工业以太网交换机',
    demoSn: 'SN-DEMO-S3128-261202',
    image: '/tour-products/gs-xmgyytw2-1.png',
    tagline: '骨干汇聚核心 · 多模式运维与精细安全策略',
    positioning: '支撑变电站与大型工业骨干环网的三层汇聚交换机',
    stages: [
      ...SHARED_EARLY_STAGES('HTXM-S3128'),
      {
        id: 'gt-stage-07-sw3',
        order: 7,
        stageTitle: '西翼三层汇聚流量、EMC 抗扰与 IP 防护验证',
        shortLabel: '西翼实验室',
        systemOwner: '西翼实验室',
        sopCode: 'H-SOP-09 / 型式与抽检',
        equipmentIds: ['SZ-INSP-067', 'SZ-INSP-052', 'SZ-INSP-048', 'SZ-INSP-056', 'SZ-INSP-046', 'SZ-INSP-076'],
        primaryEquipmentId: 'SZ-INSP-067',
        factoryCommand: {
          action: 'equipment',
          equipmentId: 'SZ-INSP-067',
          atmosphere: 'exhibition',
        },
        realLedgerSpec: 'BigTao-220 网络测试仪、T3000A 流量仪、SUR 700 浪涌仪、CIT61000-25 射频传导抗扰、RK2672AM 耐压仪、QY-800IPX1-6 防水试验箱',
        demoInspectionEvidence: '高端口密度满载路由转发、射频传导抗扰度、电气绝缘耐压与外壳防尘防水抽检。',
        whyItBuildsTrust: '骨干汇聚节点一旦失效将波及全站，西翼全栈流量 + EMC + 安规实验室为三层核心提供硬证据背书。',
        basis: 'real-ledger',
        voiceText: '针对定位骨干汇聚的 HTXM-S3128 三层交换机，西翼实验室联合执行 BigTao-220 与 T3000A 满载路由流量验证、SUR 700 雷击浪涌与射频传导抗扰、耐压绝缘及防水试验，确保骨干通信稳如磐石。',
      },
      SHARED_FINAL_STAGE('HTXM-S3128'),
    ],
  },
  {
    id: 'D-SM-DW-HTGX',
    family: '玄铭系列',
    name: '双模通信模块（单相电能表）',
    demoSn: 'SN-DEMO-DSMDW-261203',
    image: '/tour-products/gs-xmzbtxmz-1-1.png',
    tagline: 'HPLC + HRF 双模融合 · OFDM 自动组网',
    positioning: '高密度微型化贴装与射频抗干扰兼顾的智能电表通信模块',
    stages: [
      ...SHARED_EARLY_STAGES('D-SM-DW-HTGX'),
      {
        id: 'gt-stage-07-mod',
        order: 7,
        stageTitle: '西翼无线射频、频谱、ESD 与高温老化验证',
        shortLabel: '西翼实验室',
        systemOwner: '西翼实验室',
        sopCode: 'H-SOP-09 / 通信与可靠性',
        equipmentIds: ['SZ-INSP-061', 'SZ-INSP-053', 'SZ-INSP-064', 'SZ-INSP-051'],
        primaryEquipmentId: 'SZ-INSP-061',
        factoryCommand: {
          action: 'equipment',
          equipmentId: 'SZ-INSP-061',
          atmosphere: 'exhibition',
        },
        realLedgerSpec: 'CMW100 通信综测仪（SZ-INSP-061）、RIGOL DSA875 频谱分析仪（SZ-INSP-053）、EA-ESD-20 静电放电发生器（SZ-INSP-064）、DHG-9246A 高温老化箱（SZ-INSP-051）',
        demoInspectionEvidence: '射频发射功率/杂散频谱扫描、静电放电抗扰度考核与满载高温持续老化早期失效筛选。',
        whyItBuildsTrust: '海量部署在居民楼与老旧台区里的通信模块，依靠精密贴片 + 射频频谱 + 高温老化把早期失效率压至最低。',
        basis: 'real-ledger',
        voiceText: '对于高密度双模通信模块，西翼实验室启用 CMW100 通信综测仪与 DSA875 频谱分析仪精确核验射频指标，叠加 EA-ESD-20 静电抗扰考核和 DHG-9246A 高温老化筛选，保障复杂台区长期高上线率。',
      },
      SHARED_FINAL_STAGE('D-SM-DW-HTGX'),
    ],
  },
]

export interface QualityGateSummary {
  step: string
  title: string
  system: string
  tagline: string
  defenseKey: string
}

export const QUALITY_GATES: QualityGateSummary[] = [
  { step: 'GATE 01', title: '来料与防潮准入', system: 'WMS', tagline: '唯一条码 + 干燥柜受控', defenseKey: '错料/受潮拦截' },
  { step: 'GATE 02', title: '上料防错与首件', system: 'MES + 制造中心', tagline: '飞达站位互锁 + 首件放行', defenseKey: '批量事故阻断' },
  { step: 'GATE 03', title: '印刷与贴装在线检', system: 'SPI + AOI', tagline: '微米级锡膏与极性扫描', defenseKey: '缺陷前移拦截' },
  { step: 'GATE 04', title: '无损与EMC老化', system: '西翼实验室', tagline: '隐藏焊点 + 极限应力筛选', defenseKey: '早衰器件过滤' },
  { step: 'GATE 05', title: '独立放行与溯源', system: '制造运营中心', tagline: '编制/放行分离 + 批次冻结', defenseKey: '零缺陷出厂承诺' },
]

export interface DrillChainStep {
  t: string
  system: 'MES' | 'WMS' | '制造运营中心' | '质量审核'
  action: string
  evidenceRecord: string
}

export interface FailureDrill {
  id: 'drill-feeder' | 'drill-spi' | 'drill-fai' | 'drill-lot'
  label: string
  severity: '高危阻断' | '前置拦截' | '批次锁定'
  triggerSummary: string
  outcomeBadge: string
  equipmentId: string
  factoryCommand: FactoryEmbedCommand
  targetSystemRoute: string
  targetSystemLabel: string
  chainSteps: DrillChainStep[]
  voiceText: string
}

export const FAILURE_DRILLS: FailureDrill[] = [
  {
    id: 'drill-feeder',
    label: '模拟：飞达错料上机',
    severity: '高危阻断',
    triggerSummary: '操作员将相近封装的 0402 替代阻容卷盘误插入 SMT-01 贴片机 F-012L 站位。',
    outcomeBadge: '0.2 秒声光互锁停机 · 错料未流入贴装',
    equipmentId: 'SZ-PROD-004',
    factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-004', atmosphere: 'exhibition' },
    targetSystemRoute: '/tour?station=GT-05',
    targetSystemLabel: '查看鸿云 MES 防错视图',
    chainSteps: [
      { t: 'T+0.0s', system: 'MES', action: '扫码枪读取卷盘条码并与 BOM / 站位表实时比对，触发料号冲突告警。', evidenceRecord: '冲突工位：SMT-01 / YS12 / F-012L' },
      { t: 'T+0.2s', system: 'MES', action: '系统向贴片机发送互锁指令，禁止启动吸嘴拾取并锁定当前换料任务。', evidenceRecord: '防呆事件单 #INTERLOCK-DEMO-01' },
      { t: 'T+1.5s', system: 'WMS', action: '核对发料单批次来源，引导仓管与班组长更换正确唯一条码料盘。', evidenceRecord: '原发料批次核查完成并记录原因' },
      { t: '闭环完成', system: '质量审核', action: '班组长复核扫码通过后自动解除互锁，全过程电子留痕可追查。', evidenceRecord: '误插料未贴装任何一片 PCB' },
    ],
    voiceText: '演示飞达错料上机拦截：当不匹配的卷盘扫入雅马哈贴片机料站时，鸿云 MES 在零点二秒内触发声光互锁并锁死开机，同时联动 WMS 核对发料批次，确保在贴装第一颗元器件之前就杜绝批量错料事故。',
  },
  {
    id: 'drill-spi',
    label: '模拟：3D SPI 少锡预警',
    severity: '前置拦截',
    triggerSummary: '连续 2 块板卡 QFN 主控焊盘锡膏体积低于 75%，疑似钢网局部开孔堵塞。',
    outcomeBadge: '自动拦截退板 · 零虚焊流入回流炉',
    equipmentId: 'SZ-PROD-002',
    factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-002', atmosphere: 'exhibition' },
    targetSystemRoute: '/manufacturing?section=issues',
    targetSystemLabel: '进入质量异常工作台',
    chainSteps: [
      { t: 'T+0.0s', system: 'MES', action: '在线 SPI 检出体积偏差异常，立即在轨道分流口拦截异常板卡。', evidenceRecord: '缺陷特征：QFN-48 少锡（演示值 68%）' },
      { t: 'T+0.8s', system: '制造运营中心', action: '自动生成待处置异常并推送工程师触发钢网自动清洗（SZ-PROD-025）。', evidenceRecord: '关联工位：德森 Classic1008 / 钢网张力' },
      { t: 'T+3.0s', system: 'MES', action: '不良板卡回退至 PCBA 清洁工位洗净重印，系统拒绝跳过 SPI 站进入贴片。', evidenceRecord: '过站路由强制互锁：未重测禁止流转' },
      { t: '闭环完成', system: '质量审核', action: '连续复测达标后恢复节拍，缺陷根因归入印刷参数经验库。', evidenceRecord: '返印成本极低 · 零回流虚焊流入' },
    ],
    voiceText: '演示 3D SPI 少锡前置拦截：在贴片之前，在线检测一旦发现锡膏体积偏低，系统立刻拦截退板并提醒清洗钢网，严禁缺陷板跳过检测进入下游贴片与回流焊，把缺陷消灭在代价最小的环节。',
  },
  {
    id: 'drill-fai',
    label: '模拟：换线首件未过审',
    severity: '高危阻断',
    triggerSummary: '切换 HTXM-S2112 新工单时，首件样品某一关键贴片位极性尚未通过独立复核。',
    outcomeBadge: '强制锁死批产放行 · 杜绝整批返工',
    equipmentId: 'SZ-PROD-007',
    factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-007', atmosphere: 'exhibition' },
    targetSystemRoute: '/manufacturing?section=firstArticles',
    targetSystemLabel: '查看首件关口工作台',
    chainSteps: [
      { t: 'T+0.0s', system: '制造运营中心', action: '首件检验关口检测到样品待确认项，自动将工单批产范围置为锁定状态。', evidenceRecord: '首件关口状态：待复核 / 限制批产' },
      { t: 'T+1.0s', system: 'MES', action: '后续批产看板显示“首件未放行”，阻止整批连续排产进炉。', evidenceRecord: '关联工艺路线版本已冻结校验' },
      { t: 'T+2.5s', system: '制造运营中心', action: '工程修正吸嘴/极性坐标后重做首件，独立质量岗上传复检结果。', evidenceRecord: '编制与复核须为不同人员账号' },
      { t: '闭环完成', system: '质量审核', action: '独立签核通过后自动放开批产授权，全程留存时间轴证据。', evidenceRecord: '放行凭证绑定具体工单与产品谱系' },
    ],
    voiceText: '演示首件未过审锁死机制：换线开机时，只有工程参数核对完毕、首件实测合格并经独立质量人员签核后，系统才允许放开批量生产权限，从制度上避免因首件疏漏酿成整批返工。',
  },
  {
    id: 'drill-lot',
    label: '模拟：批次隐患 3 秒隔离',
    severity: '批次锁定',
    triggerSummary: '收到上游供应商某批次阻容器件来料异常通告，需立即排查受影响板卡范围。',
    outcomeBadge: '3 秒圈定全链范围 · 冻结关联在库与在制',
    equipmentId: 'SZ-PROD-031',
    factoryCommand: {
      action: 'fly',
      atmosphere: 'cleanroom',
      position: [13.5, 4.4, 3.8],
      target: [10.0, 1.0, -4.8],
      shellCutaway: true,
    },
    targetSystemRoute: '/manufacturing?section=holds',
    targetSystemLabel: '查看物料隔离工作台',
    chainSteps: [
      { t: 'T+0.0s', system: '制造运营中心', action: '在物料隔离工作台输入问题批次号，秒级反查关联单板序列号与装配件。', evidenceRecord: '装配谱系反查：已锁定受影响范围' },
      { t: 'T+1.2s', system: 'WMS', action: '同步冻结库内同批次未领用料盘，禁止任何扫码出库或跨仓调拨。', evidenceRecord: '库内余料状态变更为：质量冻结' },
      { t: 'T+2.8s', system: '制造运营中心', action: '对已在库成品自动标记“待处置”，拦截最终发运装箱流程。', evidenceRecord: '客户交付空间同步隐藏未复核批次' },
      { t: '闭环完成', system: '质量审核', action: '完成复检/返工/报废核销审批与独立复核后，方可解除冻结归档。', evidenceRecord: '可出具完整受影响与未受影响清单' },
    ],
    voiceText: '演示批次隐患三秒隔离追溯：一旦外部或内部发现某批次器件风险，制造运营中心按装配谱系秒级反查所有关联单板，同时联动 WMS 冻结在库余料、拦截成品出库，给出清晰可核查的影响范围清单。',
  },
]

export type EcosystemCategory = 'all' | 'smt' | 'optical' | 'emc' | 'env' | 'rf'

export interface EcosystemAssetChip {
  id: string
  name: string
  model: string
  category: Exclude<EcosystemCategory, 'all'>
  capability: string
  factoryCommand: FactoryEmbedCommand
}

export const ECOSYSTEM_CATEGORY_LABELS: Record<EcosystemCategory, string> = {
  all: '全部核心装备',
  smt: '双线 SMT 与三防',
  optical: '在线光学与无损',
  emc: '电力级 EMC 抗扰',
  env: '环境气候与安规',
  rf: '通信与射频仪',
}

export const ECOSYSTEM_ASSETS: EcosystemAssetChip[] = [
  { id: 'SZ-PROD-002', name: '全自动锡膏印刷机', model: '德森 Classic1008', category: 'smt', capability: '双刮刀视觉对位精密印刷', factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-002' } },
  { id: 'SZ-PROD-004', name: '高速贴片机', model: '雅马哈 YS12', category: 'smt', capability: '高速飞拍光学贴装主力', factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-004' } },
  { id: 'SZ-PROD-005', name: '泛用贴片机', model: '雅马哈 YS12', category: 'smt', capability: 'BGA / QFN 与异形器件贴装', factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-005' } },
  { id: 'SZ-PROD-007', name: '多温区回流焊炉', model: 'HELLER 1809EXL', category: 'smt', capability: '4.65m 精密无铅热工曲线', factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-007' } },
  { id: 'SZ-PROD-012', name: '波峰焊', model: '通孔插件焊接', category: 'smt', capability: '大功率接口高可靠焊接', factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-012' } },
  { id: 'SZ-PROD-023', name: '自动三防涂覆线体', model: '涂覆 + UV 固化', category: 'smt', capability: '防潮/防盐雾/防凝露保护', factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-023' } },
  { id: 'SZ-PROD-019', name: '在线 3D SPI', model: '锡膏厚度检测', category: 'optical', capability: '贴片前定量拦截印刷缺陷', factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-019' } },
  { id: 'SZ-PROD-009', name: '离线 2D AOI', model: 'EKT-VT-680U', category: 'optical', capability: '全板极性/偏移/虚焊检测', factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-009' } },
  { id: 'SZ-PROD-022', name: '波峰焊后 AOI', model: '焊后全检', category: 'optical', capability: '插件面焊点二次复检', factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-022' } },
  { id: 'SZ-PROD-031', name: '离线 X-Ray', model: '无损透视仪', category: 'optical', capability: 'BGA 底部隐藏焊球透视检查', factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-031' } },
  { id: 'SZ-INSP-071', name: '显微镜', model: 'JX-SZM', category: 'optical', capability: '显微金相与返修质量核查', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-071' } },
  { id: 'SZ-INSP-048', name: '雷击浪涌发生器', model: 'SUR 700', category: 'emc', capability: '电力电网级浪涌抗扰试验', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-048' } },
  { id: 'SZ-INSP-050', name: '阻尼振荡波发生器', model: 'OWI T3', category: 'emc', capability: '变电站开关操作振荡波测试', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-050' } },
  { id: 'SZ-INSP-056', name: '射频场感应抗扰系统', model: 'CIT61000-25', category: 'emc', capability: '射频传导干扰模拟抗扰', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-056' } },
  { id: 'SZ-INSP-063', name: '多功能抗扰度测试仪', model: 'EMC T02 W', category: 'emc', capability: 'EFT 脉冲群与综合浪涌考核', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-063' } },
  { id: 'SZ-INSP-064', name: '静电放电发生器', model: 'EA-ESD-20', category: 'emc', capability: '接触与空气静电抗扰试验', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-064' } },
  { id: 'SZ-INSP-057', name: '工频磁场发生器', model: 'PFM 1200', category: 'emc', capability: '高压变电工频磁场考核', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-057' } },
  { id: 'SZ-INSP-046', name: '耐压测试仪', model: 'RK2672AM', category: 'env', capability: '交直流电气绝缘耐压安规', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-046' } },
  { id: 'SZ-INSP-047', name: '绝缘测试多用仪', model: 'UT5583', category: 'env', capability: '绝缘电阻与电气安全测量', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-047' } },
  { id: 'SZ-INSP-066', name: '恒温恒湿试验箱', model: 'QY-B-408B', category: 'env', capability: '高低温交变湿热环境筛选', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-066' } },
  { id: 'SZ-INSP-051', name: '高温老化干燥箱', model: 'DHG-9246A', category: 'env', capability: '满载高温持续老化筛选', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-051' } },
  { id: 'SZ-INSP-076', name: '防水试验箱', model: 'QY-800IPX1-6', category: 'env', capability: 'IPX1–6 户外防水等级试验', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-076' } },
  { id: 'SZ-INSP-061', name: '通信制造测试装置', model: 'CMW100', category: 'rf', capability: '多模无线信道与射频综合测控', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-061' } },
  { id: 'SZ-INSP-053', name: '频谱分析仪', model: 'DSA875', category: 'rf', capability: '射频发射杂散与频谱纯净度', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-053' } },
  { id: 'SZ-INSP-052', name: '以太网流量测试仪', model: 'T3000A', category: 'rf', capability: '交换机线速吞吐与丢包率验证', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-052' } },
  { id: 'SZ-INSP-067', name: '网络功能测试仪', model: 'BigTao-220', category: 'rf', capability: '二/三层环网倒换与协议压测', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-067' } },
  { id: 'SZ-INSP-054', name: '数字示波器', model: 'UPO1204X', category: 'rf', capability: '高速总线时序与电源纹波分析', factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-054' } },
]

export interface HostXrayPreset {
  id: string
  title: string
  equipmentId: string
  zoneLabel: string
  highlight: string
  principle: string
  factoryCommand: FactoryEmbedCommand
  voiceText: string
}

export const HOST_XRAY_PRESETS: HostXrayPreset[] = [
  {
    id: 'xray-classic1008',
    title: '德森 Classic1008 全自动印刷',
    equipmentId: 'SZ-PROD-002',
    zoneLabel: 'Z2 印刷区 · 360° 暗棚剖视',
    highlight: '光学定位 + 双刮刀恒压印刷',
    principle: '自动对准钢网 Fiducial 基准点，匀速刮印后衔接在线 SPI 形成第一道品质闭环。',
    factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-002', atmosphere: 'exhibition' },
    voiceText: '现场讲解：面前这台德森 Classic1008 是产线精密印刷核心，配合钢网光学对位与双刮刀闭环恒压，为后续高密度 QFN 与微小阻容奠定均匀一致的锡膏基础。',
  },
  {
    id: 'xray-ys12',
    title: '雅马哈 YS12 高速贴片机',
    equipmentId: 'SZ-PROD-004',
    zoneLabel: 'Z3 贴片区 · 360° 暗棚剖视',
    highlight: '多吸嘴飞拍视觉 + 飞达防错',
    principle: '伺服龙门带动吸嘴高速拾取，在飞行途中完成光学对中纠偏，并与鸿云 MES 料站实时互锁。',
    factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-004', atmosphere: 'exhibition' },
    voiceText: '现场讲解：雅马哈 YS12 将高节拍速度与微米级视觉飞拍精度融为一体，每条飞达料站均与鸿云 MES 强绑定，实现高速与零错料并重。',
  },
  {
    id: 'xray-heller',
    title: 'HELLER 1809EXL 回流焊炉',
    equipmentId: 'SZ-PROD-007',
    zoneLabel: 'Z4 回流区 · 360° 暗棚剖视',
    highlight: '4.65m 多温区无铅热工曲线',
    principle: '独立控温预热、恒温、峰值回流与强化冷却段，炉顶规范双立管排风维持洁净环境。',
    factoryCommand: { action: 'studio', equipmentId: 'SZ-PROD-007', atmosphere: 'exhibition' },
    voiceText: '现场讲解：HELLER 1809EXL 为美系标杆级无铅回流焊炉，具备独立可控的多温区热风循环与稳定峰值窗口，确保大铜面工控主板与微型模块同步高质量润湿成型。',
  },
  {
    id: 'xray-coat',
    title: 'X-Ray 无损透视与三防涂覆',
    equipmentId: 'SZ-PROD-031',
    zoneLabel: 'Z8 后段防护区 · 现场聚焦',
    highlight: '隐藏焊球透视 + 户外防腐铠甲',
    principle: '离线 X-Ray 透视检查芯片底部盲焊球空洞率，自动三防涂覆为工业现场提供防潮防盐雾保护。',
    factoryCommand: { action: 'equipment', equipmentId: 'SZ-PROD-031', atmosphere: 'exhibition' },
    voiceText: '现场讲解：这里展示的是肉眼看不见的质量保险——X-Ray 无损透视查清芯片底部隐蔽焊点，再经自动三防涂覆线，确保产品在电力户外高湿环境中长周期稳定服役。',
  },
  {
    id: 'xray-emc',
    title: '西翼电力级 EMC 与安规区',
    equipmentId: 'SZ-INSP-048',
    zoneLabel: 'LAB-EMC / 安规 · 现场聚焦',
    highlight: 'SUR 700 浪涌 + RK2672AM 耐压',
    principle: '完整覆盖雷击浪涌、阻尼振荡波、静电放电、射频传导与交直流耐压绝缘等严苛考核。',
    factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-048', atmosphere: 'exhibition' },
    voiceText: '现场讲解：西翼实验室配备了雷击浪涌、阻尼振荡波与耐压绝缘测试矩阵，不必外送排队即可完成关键电力级 EMC 与安规自验证，大幅提升产品迭代与品质把控速度。',
  },
  {
    id: 'xray-rf',
    title: 'CMW100 通信综测与流量仪',
    equipmentId: 'SZ-INSP-061',
    zoneLabel: 'LAB-COM · 现场聚焦',
    highlight: 'CMW100 + DSA875 + BigTao-220',
    principle: '同时验证无线射频双模模块通信质量及二/三层工业交换机线速吞吐与环网倒换性能。',
    factoryCommand: { action: 'equipment', equipmentId: 'SZ-INSP-061', atmosphere: 'exhibition' },
    voiceText: '现场讲解：这里是产品出厂前的通信性能考场，CMW100 与频谱分析仪严格卡控双模模块射频指标，BigTao 与 T3000A 验证工业交换机线速与快速环网倒换。',
  },
]

export const EXECUTIVE_BRIEF_CLIP = {
  id: 'exec-brief-3min',
  title: '高管速览 · 1 分钟核心优势',
  voiceText:
    '尊敬的来宾，用两分钟概括汇铭智造的核心竞争力：第一，产研测高度一体。小洲云二楼 44.3 米洁净厅内，不仅配置双线 SMT、波峰焊与三防涂覆，更罕见配齐西翼电力级 EMC、环境湿热老化、防水及通信综测实验室，共计 76 台实账设备与 11 道标准工序。第二，全流程数字防呆。ERP 管齐套、WMS 管条码批次、鸿云 MES 管上料互锁与过站校验，制造运营中心沉淀单板谱系与独立放行凭证。第三，产品与工厂相互背书。玄铭工业交换机与双模通信模块正是在这套可核验的制造与检验防线下稳定产出，让每一次关键电力与工业现场交付都经得起专业审视。',
}
