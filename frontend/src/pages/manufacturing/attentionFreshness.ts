/** Schedule a fresh server read at the earliest personal reminder, independent of wall clock. */
export function reminderDue(checkedAt:string,deadline:string|null,elapsedMs:number):boolean {
  if(deadline===null)return false
  const checked=Date.parse(checkedAt),expiry=Date.parse(deadline)
  if(!Number.isFinite(checked)||!Number.isFinite(expiry)||!Number.isFinite(elapsedMs)||elapsedMs<0)return true
  return checked+elapsedMs>=expiry
}
