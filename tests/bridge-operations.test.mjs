import assert from 'node:assert/strict'
import test from 'node:test'
import {runtimeLabels,bridgeTime,operationLabels} from '../frontend/src/pages/inventory/bridgeOperations.ts'
test('delayed disabled stopped and unavailable receiver do not claim running',()=>{
 for(const state of ['delayed','disabled','stopped','unknown','starting','retrying'])assert.notEqual(runtimeLabels[state],runtimeLabels.running)
 assert.match(runtimeLabels.stopped,/停止/);assert.match(runtimeLabels.delayed,/超时/)
})
test('missing process completion is unknown rather than a prior startup success',()=>{
 assert.match(bridgeTime(null),/尚无/);assert.match(bridgeTime(undefined),/尚无/)
 assert.match(bridgeTime('2026-10-15T00:30:00+00:00'),/8:30:00|08:30:00/)
})
test('receipt backlog review stale evidence and stock difference remain separate decisions',()=>{
 assert.equal(new Set(['pending','review','stale','blocked','consistent'].map(v=>operationLabels[v])).size,5)
})
