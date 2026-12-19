import test from 'node:test'
import assert from 'node:assert/strict'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { analyzeBuild, assertBudget, staticClosure } from './build-budget.mjs'

test('static dependency walk handles shared modules and cycles, and does not eagerly follow dynamic routes', () => {
  const manifest = { entry: { imports: ['shared','home'], dynamicImports: ['scanner'] }, home: { imports: ['shared'] }, shared: { imports: ['entry'] }, scanner: {} }
  assert.deepEqual(new Set(staticClosure(manifest,['entry'])),new Set(['entry','shared','home']))
  assert.throws(() => staticClosure(manifest,['missing']),/Missing build dependency/)
})

test('budget rejects eager scanner dependencies and excessive page or chunk size', () => {
  const report = { routes: { home: { js_bytes: 300000, files: [] }, manufacturing: { js_bytes: 700000 } }, largest_chunk: { bytes: 490000 } }
  assert.doesNotThrow(() => assertBudget(report))
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, recovery: { js_bytes: 880001 } } }),/Recovery/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/RecoveryWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, genealogy: { js_bytes: 880001 } } }),/Genealogy/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/GenealogyWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, materials: { js_bytes: 880001 } } }),/Material/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/MaterialWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, processes: { js_bytes: 880001 } } }),/Process/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/ProcessWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, order_execution: { js_bytes: 880001 } } }),/Order execution/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/OrderExecution.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, equipment: { js_bytes: 880001 } } }),/Equipment/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/EquipmentWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, monitoring: { js_bytes: 880001 } } }),/Monitoring/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/MonitoringWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, responsibility: { js_bytes: 880001 } } }),/Responsibility/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/ResponsibilityPanel.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, environment: { js_bytes: 880001 } } }),/Environment/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/EnvironmentWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, care: { js_bytes: 880001 } } }),/Care/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/EquipmentCare.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, home: { js_bytes: 510000,files: [] } } }),/Home/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, interop: { js_bytes: 880001 } } }),/Interop/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/InteropWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, timeline: { js_bytes: 880001 } } }),/Timeline/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/TimelineWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, energy: { js_bytes: 880001 } } }),/Energy/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/EnergyWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, tasks: { js_bytes: 880001 } } }),/Tasks/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/TaskWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, quality: { js_bytes: 880001 } } }),/Quality/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, manufacturing: { js_bytes: 700000, module_keys: ['src/pages/manufacturing/QualityWorkbench.tsx'] } } }),/before selection/)
  assert.throws(() => assertBudget({ ...report, largest_chunk: { bytes: 510000 } }),/chunk/)
  assert.throws(() => assertBudget({ ...report, routes: { ...report.routes, home: { js_bytes: 300000,files: [{file:'assets/ScannerModal.js'}] } } }),/Unrelated/)
})

test('actual production build has on-demand routes and stays within budgets', () => {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..')
  const report = analyzeBuild(path.join(root,'frontend/dist'))
  assertBudget(report)
  assert.ok(report.dynamic_routes.length >= 20)
  assert.ok(report.routes.home.css_bytes < report.routes.manufacturing.css_bytes)
})
