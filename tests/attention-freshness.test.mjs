import {test} from 'node:test'
import assert from 'node:assert/strict'
import {reminderDue} from '../frontend/src/pages/manufacturing/attentionFreshness.ts'
test('personal reminder triggers a server read at its exact boundary without using browser wall clock',()=>{
  assert.equal(reminderDue('2026-10-11T00:00:00Z','2026-10-11T00:01:00Z',59999),false)
  assert.equal(reminderDue('2026-10-11T00:00:00Z','2026-10-11T00:01:00Z',60000),true)
  assert.equal(reminderDue('2026-10-11T08:00:00+08:00','2026-10-11T00:01:00Z',60000),true)
})
test('bad reminder timing requires rereading while no scheduled reminder does not poll each second',()=>{
  assert.equal(reminderDue('bad',null,Infinity),false)
  for(const [checked,until,elapsed] of [['bad','2026-10-11T00:01:00Z',0],['2026-10-11T00:00:00Z','bad',0],['2026-10-11T00:00:00Z','2026-10-11T00:01:00Z',-1],['2026-10-11T00:00:00Z','2026-10-11T00:01:00Z',Infinity]])assert.equal(reminderDue(checked,until,elapsed),true)
})
