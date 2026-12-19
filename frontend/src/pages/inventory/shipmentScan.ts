export function parseShippingCode(raw:string,purpose:string='unit'):string{
  if(typeof raw!=='string'||raw.length>180||[...raw].some(c=>c.charCodeAt(0)<32||c.charCodeAt(0)===127))throw new Error('请逐个扫描完整标签，不接受多行或控制字符。')
  const code=raw.trim()
  const box=/^HM1\|shipping_box\|([1-9][0-9]{0,18})\|[a-f0-9]{64}$/u.exec(code)
  if(box){if(BigInt(box[1])>=2n**63n)throw new Error('箱标签编号超出有效范围。');return code}
  if(purpose==='locate'&&code.length>=2&&code.length<=120&&!code.includes('|')&&!/^[A-Za-z][A-Za-z0-9+.-]*:/u.test(code))return code
  const serial=code.startsWith('HM1|unit|')?code.slice(9):code
  if(!/^[\p{L}\p{N}_.-]{2,100}$/u.test(serial))throw new Error('请扫描单件编号或本平台箱标签，网址不会被打开。')
  return code
}
export function appendScannedSerial(current:string[],serial:string){
  if(current.includes(serial))throw new Error(`${serial} 已在本次清单，无需重复扫描。`)
  if(current.length>=100)throw new Error('本箱已达100件，请先核对并保存当前清单。')
  return [...current,serial]
}
export function scanContextKey(purpose:string,params:Record<string,unknown>){return JSON.stringify({purpose,...params})}
