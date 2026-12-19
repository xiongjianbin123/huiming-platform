import fs from 'node:fs'
import path from 'node:path'
import { gzipSync } from 'node:zlib'
import { fileURLToPath } from 'node:url'

export function staticClosure(manifest, roots) {
  const seen = new Set()
  const pending = [...roots]
  while (pending.length) {
    const key = pending.pop()
    if (seen.has(key)) continue
    if (!manifest[key]) throw new Error(`Missing build dependency: ${key}`)
    seen.add(key)
    pending.push(...(manifest[key].imports || []))
  }
  return [...seen]
}

function asset(dist, file) {
  const location = fs.realpathSync(path.resolve(dist, file))
  if (!location.startsWith(fs.realpathSync(dist) + path.sep)) throw new Error('Asset is outside build directory')
  const content = fs.readFileSync(location)
  return { file, bytes: content.length, gzip_bytes: gzipSync(content).length }
}

export function analyzeBuild(dist) {
  const manifest = JSON.parse(fs.readFileSync(path.join(dist, '.vite/manifest.json'), 'utf8'))
  const entry = Object.keys(manifest).find(key => manifest[key].isEntry)
  if (!entry) throw new Error('Build entry is missing')
  const targets = {
    home: ['src/pages/portal/Portal.tsx'],
    manufacturing: ['src/pages/manufacturing/Manufacturing.tsx'],
    recovery: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/RecoveryWorkbench.tsx'],
    signals: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/SignalWorkbench.tsx'],
    equipment: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/EquipmentWorkbench.tsx'],
    materials: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/MaterialWorkbench.tsx'],
    handling: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/HandlingWorkbench.tsx'],
    genealogy: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/GenealogyWorkbench.tsx'],
    processes: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/ProcessWorkbench.tsx'],
    order_execution: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/OrderExecution.tsx'],
    tooling: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/ToolingWorkbench.tsx'],
    care: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/EquipmentCare.tsx'],
    spares: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/SpareWorkbench.tsx'],
    environment: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/EnvironmentWorkbench.tsx'],
    quality: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/QualityWorkbench.tsx'],
    interop: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/InteropWorkbench.tsx'],
    timeline: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/TimelineWorkbench.tsx'],
    energy: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/EnergyWorkbench.tsx'],
    tasks: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/TaskWorkbench.tsx'],
    responsibility: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/ResponsibilityWorkbench.tsx'],
    monitoring: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/MonitoringWorkbench.tsx'],
    attention: ['src/pages/manufacturing/Manufacturing.tsx', 'src/pages/manufacturing/AttentionWorkbench.tsx'],
    erp_dashboard: ['src/components/layout/AppLayout.tsx', 'src/pages/dashboard/Dashboard.tsx'],
    wms_inventory: ['src/components/layout/WmsLayout.tsx', 'src/pages/wms/WmsInventory.tsx'],
    login: ['src/pages/wms/WmsLogin.tsx'],
  }
  const routes = {}
  for (const [name, roots] of Object.entries(targets)) {
    for (const key of roots) if (!manifest[key]?.isDynamicEntry) throw new Error(`Route must load on demand: ${key}`)
    const closure = staticClosure(manifest, [entry, ...roots])
    const files = new Set(closure.map(key => manifest[key].file))
    const styles = new Set(closure.flatMap(key => manifest[key].css || []))
    const js = [...files].filter(file => file.endsWith('.js')).map(file => asset(dist, file))
    const css = [...styles].map(file => asset(dist, file))
    routes[name] = { js_bytes: js.reduce((total,item) => total + item.bytes, 0), gzip_js_bytes: js.reduce((total,item) => total + item.gzip_bytes, 0), css_bytes: css.reduce((total,item) => total + item.bytes, 0), files: js, css, module_keys: closure }
  }
  const chunks = [...new Set(Object.values(manifest).map(item => item.file))].filter(file => file.endsWith('.js')).map(file => asset(dist,file))
  return { basis: 'Static import closure for entry and selected route; excludes other dynamic routes, images, API payloads and runtime worker downloads. Gzip is an estimate, not observed network transfer.', routes, largest_chunk: chunks.sort((a,b) => b.bytes-a.bytes)[0], dynamic_routes: Object.entries(manifest).filter(([,item]) => item.isDynamicEntry).map(([key]) => key) }
}

export function assertBudget(report) {
  if (report.routes.handling && report.routes.handling.js_bytes > 880000) throw new Error('Handling JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/HandlingWorkbench.tsx')) throw new Error('Handling workbench is loaded before selection')
  if (report.routes.genealogy && report.routes.genealogy.js_bytes > 880000) throw new Error('Genealogy workbench JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/GenealogyWorkbench.tsx')) throw new Error('Genealogy workbench is loaded before selection')
  if (report.routes.materials && report.routes.materials.js_bytes > 880000) throw new Error('Material workbench JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/MaterialWorkbench.tsx')) throw new Error('Material workbench is loaded before selection')
  if (report.routes.processes && report.routes.processes.js_bytes > 880000) throw new Error('Process workbench JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/ProcessWorkbench.tsx')) throw new Error('Process workbench is loaded before selection')
  if (report.routes.order_execution && report.routes.order_execution.js_bytes > 880000) throw new Error('Order execution JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/OrderExecution.tsx')) throw new Error('Order execution is loaded before selection')
  if (report.routes.equipment && report.routes.equipment.js_bytes > 880000) throw new Error('Equipment archive JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/EquipmentWorkbench.tsx')) throw new Error('Equipment archive is loaded before selection')
  if (report.routes.home.js_bytes > 500000) throw new Error('Home JavaScript exceeds 500 kB')
  if (report.routes.manufacturing.js_bytes > 850000) throw new Error('Manufacturing JavaScript exceeds 850 kB')
  if (report.routes.recovery && report.routes.recovery.js_bytes > 880000) throw new Error('Recovery JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/RecoveryWorkbench.tsx')) throw new Error('Recovery workbench is loaded before selection')
  if (report.routes.signals && report.routes.signals.js_bytes > 880000) throw new Error('Signals JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/SignalWorkbench.tsx')) throw new Error('Signals workbench is loaded before selection')
  if (report.routes.tooling && report.routes.tooling.js_bytes > 880000) throw new Error('Tooling JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/ToolingWorkbench.tsx')) throw new Error('Tooling workbench is loaded before selection')
  if (report.routes.care && report.routes.care.js_bytes > 880000) throw new Error('Care JavaScript exceeds 880 kB')
  if (report.routes.spares && report.routes.spares.js_bytes > 890000) throw new Error('Spares JavaScript exceeds 890 kB')
  if (report.routes.environment && report.routes.environment.js_bytes > 880000) throw new Error('Environment JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/EnvironmentWorkbench.tsx')) throw new Error('Environment workbench is loaded before selection')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/SpareWorkbench.tsx')) throw new Error('Spares workbench is loaded before selection')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/EquipmentCare.tsx')) throw new Error('Care workbench is loaded before selection')
  if (report.routes.interop && report.routes.interop.js_bytes > 880000) throw new Error('Interop JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/InteropWorkbench.tsx')) throw new Error('Interop workbench is loaded before selection')
  if (report.routes.timeline && report.routes.timeline.js_bytes > 880000) throw new Error('Timeline JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/TimelineWorkbench.tsx')) throw new Error('Timeline workbench is loaded before selection')
  if (report.routes.energy && report.routes.energy.js_bytes > 880000) throw new Error('Energy JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/EnergyWorkbench.tsx')) throw new Error('Energy workbench is loaded before selection')
  if (report.routes.tasks && report.routes.tasks.js_bytes > 880000) throw new Error('Tasks JavaScript exceeds 880 kB')
  if (report.routes.responsibility && report.routes.responsibility.js_bytes > 880000) throw new Error('Responsibility JavaScript exceeds 880 kB')
  if (report.routes.monitoring && report.routes.monitoring.js_bytes > 880000) throw new Error('Monitoring JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/MonitoringWorkbench.tsx')) throw new Error('Monitoring workbench is loaded before selection')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/ResponsibilityWorkbench.tsx') || report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/ResponsibilityPanel.tsx')) throw new Error('Responsibility is loaded before selection')
  if (report.routes.attention && report.routes.attention.js_bytes > 880000) throw new Error('Personal attention JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/AttentionWorkbench.tsx')) throw new Error('Personal attention is loaded before selection')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/TaskWorkbench.tsx')) throw new Error('Task workbench is loaded before selection')
  if (report.routes.quality && report.routes.quality.js_bytes > 880000) throw new Error('Quality JavaScript exceeds 880 kB')
  if (report.routes.manufacturing.module_keys?.includes('src/pages/manufacturing/QualityWorkbench.tsx')) throw new Error('Quality analysis is loaded before selection')
  if (report.largest_chunk.bytes > 500000) throw new Error('A JavaScript chunk exceeds 500 kB')
  if (report.routes.home.files.some(item => /ScannerModal|Manufacturing|Wms|date-picker|table-/.test(item.file))) throw new Error('Unrelated business code is loaded by home')
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
  const report = analyzeBuild(path.join(root,'frontend/dist'))
  assertBudget(report)
  const destination = process.argv.indexOf('--write-report')
  if (destination !== -1) {
    const baseline = JSON.parse(fs.readFileSync(path.join(root,'.runtime/loading-baseline.json'),'utf8'))
    baseline.basis = 'Before optimization: working-tree production build including pre-existing uncommitted WMS pages.'
    const output = { ...report, baseline, home_js_reduction_percent: Number(((1-report.routes.home.js_bytes/baseline.js_bytes)*100).toFixed(2)) }
    fs.writeFileSync(path.resolve(root,process.argv[destination+1]),JSON.stringify(output,null,2)+'\n')
  }
  console.log(JSON.stringify({ home: report.routes.home.js_bytes, manufacturing: report.routes.manufacturing.js_bytes, largest_chunk: report.largest_chunk.bytes, dynamic_routes: report.dynamic_routes.length }))
}
