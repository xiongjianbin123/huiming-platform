import { useEffect, useRef, useState } from 'react'
import { Modal, Button, Tabs, Space, Spin, Typography, Alert } from 'antd'
import { CameraOutlined, FileTextOutlined, ScanOutlined } from '@ant-design/icons'
import { BrowserMultiFormatReader } from '@zxing/browser'
import { createWorker } from 'tesseract.js'

const { Text } = Typography

interface Props {
  open: boolean
  onClose: () => void
  onResult: (value: string) => void
  title?: string
}

export default function ScannerModal({ open, onClose, onResult, title = '扫码 / 拍字识别' }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const readerRef = useRef<BrowserMultiFormatReader | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const [activeTab, setActiveTab] = useState('barcode')
  const [ocrLoading, setOcrLoading] = useState(false)
  const [ocrResult, setOcrResult] = useState('')
  const [error, setError] = useState('')
  const [scanning, setScanning] = useState(false)

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(t => t.stop())
      streamRef.current = null
    }
    readerRef.current = null
    setScanning(false)
  }

  const startBarcode = async () => {
    setError('')
    setScanning(true)
    try {
      const reader = new BrowserMultiFormatReader()
      readerRef.current = reader
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 1280 }, height: { ideal: 720 } }
      })
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
      reader.decodeFromStream(stream, videoRef.current!, (result, _err) => {
        if (result) {
          const text = result.getText()
          stopCamera()
          onResult(text)
          onClose()
        }
      })
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e)
      setError('无法访问摄像头：' + msg)
      setScanning(false)
    }
  }

  const startOcrCamera = async () => {
    setError('')
    setOcrResult('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 1280 }, height: { ideal: 720 } }
      })
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
      setScanning(true)
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e)
      setError('无法访问摄像头：' + msg)
    }
  }

  const captureAndOcr = async () => {
    if (!videoRef.current || !canvasRef.current) return
    const video = videoRef.current
    const canvas = canvasRef.current
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d')!.drawImage(video, 0, 0)
    setOcrLoading(true)
    setOcrResult('')
    try {
      const worker = await createWorker('eng+chi_sim', 1, {
        workerPath: 'https://cdn.jsdelivr.net/npm/tesseract.js@7/dist/worker.min.js',
        langPath: 'https://tessdata.projectnaptha.com/4.0.0',
        corePath: 'https://cdn.jsdelivr.net/npm/tesseract.js-core@5/tesseract-core-simd-lstm.wasm.js',
        logger: () => {},
      })
      const { data } = await worker.recognize(canvas)
      await worker.terminate()
      const cleaned = data.text.replace(/\s+/g, ' ').trim()
      setOcrResult(cleaned)
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e)
      setError('识别失败：' + msg)
    } finally {
      setOcrLoading(false)
    }
  }

  const useOcrResult = () => {
    if (ocrResult) {
      onResult(ocrResult)
      onClose()
    }
  }

  useEffect(() => {
    if (open) {
      setOcrResult('')
      setError('')
      if (activeTab === 'barcode') startBarcode()
      else startOcrCamera()
    } else {
      stopCamera()
    }
    return () => stopCamera()
  }, [open, activeTab])

  const handleTabChange = (key: string) => {
    stopCamera()
    setOcrResult('')
    setError('')
    setActiveTab(key)
  }

  return (
    <Modal
      title={<Space><ScanOutlined />{title}</Space>}
      open={open}
      onCancel={() => { stopCamera(); onClose() }}
      footer={null}
      width={420}
      styles={{ body: { padding: '12px 16px' } }}
    >
      <Tabs
        activeKey={activeTab}
        onChange={handleTabChange}
        items={[
          { key: 'barcode', label: <span><ScanOutlined /> 扫条码</span> },
          { key: 'ocr', label: <span><FileTextOutlined /> 拍文字</span> },
        ]}
      />

      {error && <Alert type="error" message={error} style={{ marginBottom: 8 }} showIcon />}

      {/* 摄像头画面 */}
      <div style={{ position: 'relative', background: '#000', borderRadius: 8, overflow: 'hidden', marginBottom: 12 }}>
        <video
          ref={videoRef}
          style={{ width: '100%', display: 'block', maxHeight: 280, objectFit: 'cover' }}
          muted
          playsInline
        />
        <canvas ref={canvasRef} style={{ display: 'none' }} />

        {/* 扫码瞄准框 */}
        {activeTab === 'barcode' && scanning && (
          <div style={{
            position: 'absolute', top: '50%', left: '50%',
            transform: 'translate(-50%, -50%)',
            width: 240, height: 100,
            border: '2px solid #1664FF',
            borderRadius: 4,
            boxShadow: '0 0 0 1000px rgba(0,0,0,0.4)',
          }} />
        )}

        {/* OCR 拍摄区域提示 */}
        {activeTab === 'ocr' && scanning && (
          <div style={{
            position: 'absolute', top: '50%', left: '50%',
            transform: 'translate(-50%, -50%)',
            width: 300, height: 160,
            border: '2px dashed #faad14',
            borderRadius: 4,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <Text style={{ color: '#faad14', fontSize: 12 }}>将文字对准框内</Text>
          </div>
        )}
      </div>

      {/* 条码提示 */}
      {activeTab === 'barcode' && (
        <Text type="secondary" style={{ fontSize: 12, display: 'block', textAlign: 'center', marginBottom: 8 }}>
          将条码对准蓝色框，自动识别
        </Text>
      )}

      {/* OCR 操作区 */}
      {activeTab === 'ocr' && (
        <Space direction="vertical" style={{ width: '100%' }}>
          <Button
            type="primary"
            icon={<CameraOutlined />}
            block
            onClick={captureAndOcr}
            loading={ocrLoading}
            disabled={!scanning}
          >
            {ocrLoading ? '识别中...' : '拍照识别'}
          </Button>

          {ocrLoading && (
            <div style={{ textAlign: 'center', padding: '8px 0' }}>
              <Spin size="small" />
              <Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>正在识别文字...</Text>
            </div>
          )}

          {ocrResult && (
            <div style={{ background: '#f5f5f5', borderRadius: 6, padding: '8px 12px' }}>
              <Text style={{ fontSize: 13, wordBreak: 'break-all' }}>{ocrResult}</Text>
              <div style={{ marginTop: 8, display: 'flex', gap: 8 }}>
                <Button size="small" type="primary" onClick={useOcrResult} style={{ flex: 1 }}>
                  使用此结果
                </Button>
                <Button size="small" onClick={() => { setOcrResult(''); captureAndOcr() }}>
                  重拍
                </Button>
              </div>
            </div>
          )}
        </Space>
      )}
    </Modal>
  )
}
