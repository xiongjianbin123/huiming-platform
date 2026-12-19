export const navigationGroups = [
  { id: 'work', title: '总览与协同', sections: ['overview','tasks','responsibility','attention','search'] },
  { id: 'site', title: '设备与现场', sections: ['signals','monitoring','equipment','care','tooling','spares'] },
  { id: 'production', title: '产品与生产', sections: ['products','routes','processes','orders','materials','handling','genealogy','trace','timeline'] },
  { id: 'quality', title: '质量与交付', sections: ['quality','issues','holds','firstArticles','releases','delivery','customerAccess','reworks','laboratory'] },
  { id: 'support', title: '环境与保障', sections: ['energy','environment','interop','engineering','audit','recovery'] },
]
const aliases: Record<string, string> = {
  quality: '检验 检测 良率 不良 复测 分析', issues: '检验 缺陷 不良 异常调查',
  laboratory: '检验 检测 试验 仪器 样品 实验', firstArticles: '首检 检验 首件确认',
  releases: '出厂 检验 放行审核', monitoring: '摄像头 视频 录像机 登录 监控',
  equipment: '机器 机台 仪器 台账 生产设备 检验设备', signals: '联网 在线 运行 停机 报警 实时状态',
  tooling: '夹具 工装 治具 模具 寿命', care: '保养 点检 维修 维护', spares: '备品 配件 更换 领用',
  processes: '工艺 工步 SMT 上板 印刷 SPI 贴片 回流焊 AOI ICT FCT 插件 焊接',
  routes: '工艺 流程 版本 配置', orders: '生产计划 齐套 缺料 BOM',
  materials: '批次 原料 供应商 来料', handling: '锡膏 湿敏 包装 回温 干燥',
  genealogy: '板卡 装配 序列号 配件', trace: '序列号 SN 检验 履历', timeline: '历史 时间线 回放',
  holds: '隔离 冻结 检验 待处置', reworks: '维修 返修 不良 复测',
  environment: '温度 湿度 静电 ESD', energy: '电 水 气 能耗 计量',
  engineering: '文件 图纸 文档 BOM 说明书', interop: '接口 API 数据导入 连接',
  recovery: '备份 恢复 服务 启动', tasks: '工作 待办 任务', responsibility: '人员 负责人 员工 分派',
  customerAccess: '客户 分享 权限', delivery: '发货 交付 包装', audit: '日志 审计 历史',
}
export const matchNavigation = (label: string, id: string, group: string, query: string) => {
  const haystack = `${label} ${id} ${group} ${aliases[id] || ''}`.toLocaleLowerCase()
  return query.trim().toLocaleLowerCase().split(/\s+/).every(word => haystack.includes(word))
}
