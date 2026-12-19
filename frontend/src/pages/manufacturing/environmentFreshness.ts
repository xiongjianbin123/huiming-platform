import type {EnvironmentCurrent} from '../../api/environment'
/** A valid current value expires on server time plus monotonic request elapsed time. */
export function shownEnvironment(current:EnvironmentCurrent,checkedAt:string,elapsedMs:number):EnvironmentCurrent{
 if(!['within_limits','outside_limits'].includes(current.state))return current
 const checked=Date.parse(checkedAt),expiry=Date.parse(current.expires_at||'')
 if(!Number.isFinite(checked)||!Number.isFinite(expiry)||!Number.isFinite(elapsedMs)||elapsedMs<0)return {...current,state:'unreadable',value:null}
 return checked+elapsedMs>=expiry?{...current,state:'expired',value:null}:current
}
