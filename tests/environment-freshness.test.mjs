import {test} from 'node:test'
import assert from 'node:assert/strict'
import {shownEnvironment} from '../frontend/src/pages/manufacturing/environmentFreshness.ts'
const reading={state:'within_limits',observation_id:1,value:'55',observed_at:'2026-10-10T12:00:00Z',expires_at:'2026-10-10T12:01:00Z'}
test('environment current value expires at the actual-time boundary using server time and monotonic elapsed',()=>{
 assert.equal(shownEnvironment(reading,'2026-10-10T12:00:59Z',999).value,'55')
 const expired=shownEnvironment(reading,'2026-10-10T12:00:59Z',1000)
 assert.equal(expired.state,'expired');assert.equal(expired.value,null);assert.equal(expired.observation_id,1)
 assert.equal(shownEnvironment({...reading,state:'outside_limits'},'2026-10-10T12:00:59Z',1000).value,null)
})
test('invalid timing clears current value while historical and uncertain states cannot become current',()=>{
 for(const [at,elapsed] of [['invalid',0],['2026-10-10T12:00:59Z',-1],['2026-10-10T12:00:59Z',Infinity]])assert.equal(shownEnvironment(reading,at,elapsed).value,null)
 assert.equal(shownEnvironment({...reading,expires_at:null},'2026-10-10T12:00:59Z',0).state,'unreadable')
 for(const state of ['pending_review','source_changed','voided','simulation','time_conflict'])assert.deepEqual(shownEnvironment({...reading,state,value:null},'2026-10-10T12:00:59Z',1000),{...reading,state,value:null})
})
