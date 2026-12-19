import type {SignalAssessment} from './signalTypes'
/** Conservative projection from server time and monotonic request elapsed time, never client wall time. */
export function shownAssessment(a:SignalAssessment,checkedAt:string,elapsedMs:number):SignalAssessment{
 if(!['fresh','unreviewed'].includes(a.state))return a
 const checked=Date.parse(checkedAt),expiry=Date.parse(a.expires_at||'')
 if(!Number.isFinite(checked)||!Number.isFinite(expiry)||!Number.isFinite(elapsedMs)||elapsedMs<0)return {...a,state:'unreadable',effective_state:'unknown'}
 return checked+elapsedMs>=expiry?{...a,state:'expired',effective_state:'unknown'}:a
}
