export type ScanIdentity = { code:string; kind:string }
const kinds = new Set(['equipment','product','process','zone','unit','lot','handling_package','board','package','order','tooling'])
export function parseScanIdentity(raw:string):ScanIdentity {
  if (typeof raw!=='string' || raw.length>180 || [...raw].some(c=>c.charCodeAt(0)<32 || c.charCodeAt(0)===127)) throw new Error('未识别到有效编号，请扫描标签上的条码或二维码。')
  const parts=raw.trim().split('|')
  const code=parts.length===3 && parts[0]==='HM1' && kinds.has(parts[1]) ? parts[2] : parts.length===1 ? parts[0] : ''
  if (!/^[\p{L}\p{N}][\p{L}\p{N}_.-]{0,119}$/u.test(code)) throw new Error('此内容不是对象编号。请使用设备、产品或物料标签；网址不会被打开。')
  return {code,kind:parts.length===3?parts[1]:''}
}
type Stream = { getTracks:()=>Array<{stop:()=>void}> }
type Controls = { stop:()=>void }
export function createScanSession() {
  let generation=0, stream:Stream|undefined, controls:Controls|undefined
  const stop=()=>{generation++;controls?.stop();controls=undefined;stream?.getTracks().forEach(track=>track.stop());stream=undefined}
  return {stop,async start<S extends Stream>(getStream:()=>Promise<S>,decode:(stream:S,found:(text:string)=>void)=>Promise<Controls>,found:(text:string)=>void,failed:()=>void) {
    stop();const token=generation
    try {
      const current=await getStream()
      if(token!==generation){current.getTracks().forEach(track=>track.stop());return}
      stream=current
      const next=await decode(current,text=>{if(token!==generation)return;stop();found(text)})
      if(token!==generation)next.stop();else controls=next
    } catch {if(token===generation){stop();failed()}}
  }}
}
