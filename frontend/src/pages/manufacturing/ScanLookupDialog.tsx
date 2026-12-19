import { useEffect, useRef, useState } from 'react'
import { Modal } from 'antd'
import { CameraOutlined, PictureOutlined, ScanOutlined } from '@ant-design/icons'
import { createScanSession, parseScanIdentity } from './scanLookup'
import type { ScanIdentity } from './scanLookup'
import './ScanLookupDialog.css'

export default function ScanLookupDialog({onClose,onLookup}:{onClose:()=>void;onLookup:(identity:ScanIdentity)=>void}) {
  const [raw,setRaw]=useState(''),[identity,setIdentity]=useState<ScanIdentity|null>(null)
  const [mode,setMode]=useState<'idle'|'camera'|'image'>('idle'),[error,setError]=useState('')
  const video=useRef<HTMLVideoElement>(null),session=useRef(createScanSession()),epoch=useRef(0)
  const cancel=()=>{epoch.current++;session.current.stop()}
  useEffect(()=>{
    const current=session.current, generation=epoch
    const hidden=()=>{if(document.hidden){generation.current++;current.stop();setMode('idle')}}
    document.addEventListener('visibilitychange',hidden)
    return ()=>{generation.current++;current.stop();document.removeEventListener('visibilitychange',hidden)}
  },[])
  const recognize=(text:string)=>{
    setMode('idle');setRaw(text.slice(0,180));setIdentity(null)
    try {setIdentity(parseScanIdentity(text));setError('')} catch(cause){setError((cause as Error).message)}
  }
  const camera=async()=>{
    cancel();const token=epoch.current;setError('');setIdentity(null);setMode('camera')
    try {
      const {BrowserMultiFormatReader}=await import('@zxing/browser')
      if(token!==epoch.current)return
      if(!navigator.mediaDevices?.getUserMedia)throw new Error()
      const reader=new BrowserMultiFormatReader()
      await session.current.start(()=>navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false}),
        (stream,found)=>reader.decodeFromStream(stream,video.current!,result=>{if(result)found(result.getText())}),
        recognize,()=>{setMode('idle');setError('摄像头未能启动，请检查浏览器权限，或选择标签图片。')})
    }catch{if(token===epoch.current){setMode('idle');setError('摄像头未能启动，请选择标签图片或手工输入编号。')}}
  }
  const image=async(file:File|undefined)=>{
    if(!file)return
    cancel();const token=epoch.current;setIdentity(null);setError('');setMode('image')
    if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>10*1024*1024){setMode('idle');setError('请选择 10 MB 以内的 PNG、JPEG 或 WebP 标签图片。');return}
    const url=URL.createObjectURL(file)
    try {const {BrowserMultiFormatReader}=await import('@zxing/browser');if(token!==epoch.current)return
      const result=await new BrowserMultiFormatReader().decodeFromImageUrl(url)
      if(token===epoch.current)recognize(result.getText())
    }catch{if(token===epoch.current){setMode('idle');setError('图片中未识别到条码或二维码，请换一张清晰的标签图片，或手工输入。')}}
    finally{URL.revokeObjectURL(url)}
  }
  return <Modal open style={{top:24}} styles={{body:{maxHeight:'calc(100dvh - 132px)',overflowY:'auto'}}} title="识别现场对象" footer={null} width={680} onCancel={()=>{cancel();onClose()}} className="mf-scan-modal" destroyOnHidden>
    <div className="mf-scan-stage">
      <video ref={video} muted playsInline hidden={mode!=='camera'} aria-label="标签取景画面" />
      {mode==='camera'?<div className="mf-scan-camera-note"><span>将条码或二维码置于画面中央</span><button onClick={()=>{cancel();setMode('idle')}}>停止摄像头</button></div>:<div className="mf-scan-placeholder"><ScanOutlined/><strong>{mode==='image'?'正在识别标签图片':'从现场标签，进入对象档案'}</strong><p>支持二维码与常见条码</p></div>}
    </div>
    <div className="mf-scan-actions"><button onClick={()=>void camera()} disabled={mode==='camera'}><CameraOutlined/> 使用摄像头</button><label><PictureOutlined/> 选择标签图片<input type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>{void image(e.target.files?.[0]);e.target.value=''}} /></label></div>
    <p className="mf-scan-local">图片在本机识别；也可以将扫码枪光标放入下方输入框。</p>
    <form onSubmit={e=>{e.preventDefault();cancel();recognize(raw)}}><label htmlFor="mf-scan-code">对象编号</label><div><input id="mf-scan-code" value={raw} maxLength={180} placeholder="例如 SZ-PROD-001" onChange={e=>{cancel();setMode('idle');setRaw(e.target.value);setIdentity(null);setError('')}}/><button>核对编号</button></div></form>
    {error&&<p className="mf-scan-error" role="alert">{error}</p>}
    {identity&&<div className="mf-scan-confirm" role="status"><div><small>已识别，等待查找</small><strong>{identity.code}</strong><span>{identity.kind?'按标签指定类型查找':'查找全部可访问对象'}</span></div><button onClick={()=>{cancel();onLookup(identity)}}>查找这个编号</button></div>}
  </Modal>
}
