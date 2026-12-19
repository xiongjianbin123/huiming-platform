import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import BrandLogo from '../../components/common/BrandLogo'
import { assetUrl, platformApps } from '../../config/platform'
import { getToken } from '../../api/wmsAuthStorage'
import {
  formatMmSs,
  GLOBAL_TOUR_CHAPTERS,
  MES_WORKBENCH_DATA,
  SYSTEM_PREVIEWS,
  XUAN_HIGHLIGHT_PRODUCTS,
  XUAN_SERIES_MATRIX,
  type GlobalTourChapter,
  type SystemModuleKey,
  type TourActId,
  type XuanShowcaseItem,
} from './tourScript'
import './GlobalTour.css'

const FACTORY_URL = platformApps.find((app) => app.id === 'factory')!.href
const MES_URL = platformApps.find((app) => app.id === 'mes')!.href

interface AudioManifest {
  totalSeconds: number
  chapters: Array<{ id: string; order: number; durationSeconds: number }>
  clips?: Record<string, string>
}

const SYSTEM_CARDS = [
  {
    key: 'manufacturing',
    badge: '系统 01 · 内网/外网协同',
    name: '制造运营中心',
    desc: '设备档案、工艺路线版本、首件关口、物料质量隔离与单板级追溯。',
    route: '/manufacturing',
    external: false,
  },
  {
    key: 'erp',
    badge: '系统 02 · 计划与成本',
    name: 'ERP 经营管理',
    desc: '销售预测、采购协同、BOM 齐套核验、生产订单与成品发运台账。',
    route: '/dashboard',
    external: false,
  },
  {
    key: 'wms',
    badge: '系统 03 · 精准仓储',
    name: 'WMS 仓储管理',
    desc: '扫码入库、批次序列号追踪、库内盘点、调拨与分级审批链把关。',
    route: '/wms/dashboard',
    external: false,
  },
  {
    key: 'mes',
    badge: '系统 04 · 企业号 Htgx',
    name: '鸿云 MES 生产执行',
    desc: '部署于公司受控内网，负责车间上料防错、过站校验与工序报工。',
    route: MES_URL,
    external: true,
  },
] as const

export default function GlobalTour() {
  const [searchParams] = useSearchParams()
  const [started, setStarted] = useState(false)
  const [chapterIndex, setChapterIndex] = useState(() => {
    const reqStation = searchParams.get('station')
    if (reqStation) {
      const idx = GLOBAL_TOUR_CHAPTERS.findIndex((c) => c.id === reqStation)
      if (idx >= 0) return idx
    }
    return 0
  })
  const [playing, setPlaying] = useState(false)
  const [muted, setMuted] = useState(false)
  const [speed, setSpeed] = useState(1.0)
  const [autoAdvance, setAutoAdvance] = useState(true)
  const [showSubtitle, setShowSubtitle] = useState(true)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [duration, setDuration] = useState(40)
  const [voiceStatus, setVoiceStatus] = useState<'idle' | 'synthesizing' | 'playing' | 'paused' | 'error'>('idle')
  const [activeHotspotId, setActiveHotspotId] = useState<string | null>(null)
  const [activeSubtitle, setActiveSubtitle] = useState<string>(GLOBAL_TOUR_CHAPTERS[0].narration)
  const [atmosphere, setAtmosphere] = useState<'exhibition' | 'cleanroom' | 'twilight'>('exhibition')
  const [manifest, setManifest] = useState<AudioManifest | null>(null)
  const [activeSubTabIdx, setActiveSubTabIdx] = useState(0)
  const [hasStaffToken] = useState(() => Boolean(getToken()))
  const [moduleViewMode, setModuleViewMode] = useState<'preview' | 'live'>(() => (getToken() ? 'live' : 'preview'))

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const blobUrlRef = useRef<string | null>(null)
  const iframeRef = useRef<HTMLIFrameElement | null>(null)
  const factoryReadyRef = useRef(false)
  const pendingFactoryCmdRef = useRef<Record<string, unknown> | null>(null)
  const autoAdvanceTimerRef = useRef<number | null>(null)

  const chapter: GlobalTourChapter = GLOBAL_TOUR_CHAPTERS[chapterIndex]

  useEffect(() => {
    setActiveSubTabIdx(0)
  }, [chapter.id])

  useEffect(() => {
    document.body.classList.add('hm-global-tour-body')
    return () => document.body.classList.remove('hm-global-tour-body')
  }, [])

  // Load pre-synthesized MiniMax audio manifest
  useEffect(() => {
    let active = true
    fetch(assetUrl('/audio/global-tour/manifest.json'))
      .then((r) => (r.ok ? r.json() : null))
      .then((data: AudioManifest | null) => {
        if (active && data) setManifest(data)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const totalTourSeconds = manifest?.totalSeconds ?? 513

  const cumulativeElapsed = useMemo(() => {
    if (!manifest) return elapsed
    let sum = 0
    for (let i = 0; i < chapterIndex; i++) {
      sum += manifest.chapters[i]?.durationSeconds ?? 40
    }
    return sum + elapsed
  }, [manifest, chapterIndex, elapsed])

  const postToFactory = useCallback((cmd: Record<string, unknown>) => {
    const frame = iframeRef.current?.contentWindow
    if (!frame || !factoryReadyRef.current) {
      pendingFactoryCmdRef.current = cmd
      return
    }
    frame.postMessage({ type: 'HM_GLOBAL_TOUR_CMD', ...cmd }, '*')
  }, [])

  // Listen for 3D Factory iframe ready signal
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.data?.type === 'HM_FACTORY_READY') {
        factoryReadyRef.current = true
        if (pendingFactoryCmdRef.current) {
          iframeRef.current?.contentWindow?.postMessage(
            { type: 'HM_GLOBAL_TOUR_CMD', ...pendingFactoryCmdRef.current },
            '*',
          )
          pendingFactoryCmdRef.current = null
        }
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [])

  // Sync 3D Factory camera & lighting whenever entering or changing Act 2 stations
  useEffect(() => {
    if (chapter.act !== 'factory' || !chapter.factoryCommand) return
    const cmd = chapter.factoryCommand
    if (cmd.atmosphere) setAtmosphere(cmd.atmosphere)
    postToFactory({ ...cmd })
  }, [chapter, postToFactory])

  const cleanupBlob = () => {
    if (blobUrlRef.current) {
      URL.revokeObjectURL(blobUrlRef.current)
      blobUrlRef.current = null
    }
  }

  const playAudioSource = useCallback(
    async (src: string, rate: number, subtitle: string, onChapterEnd: boolean) => {
      if (autoAdvanceTimerRef.current !== null) {
        window.clearTimeout(autoAdvanceTimerRef.current)
        autoAdvanceTimerRef.current = null
      }
      if (!audioRef.current) {
        audioRef.current = new Audio()
      }
      const audio = audioRef.current
      audio.pause()
      audio.src = src
      audio.playbackRate = rate
      audio.muted = muted
      setActiveSubtitle(subtitle)
      setElapsed(0)

      audio.onloadedmetadata = () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0) {
          setDuration(audio.duration)
        }
      }
      audio.ontimeupdate = () => {
        setElapsed(audio.currentTime || 0)
      }
      audio.onended = () => {
        setPlaying(false)
        setVoiceStatus('paused')
        setActiveHotspotId(null)
        if (onChapterEnd && autoAdvance) {
          autoAdvanceTimerRef.current = window.setTimeout(() => {
            setChapterIndex((idx) => (idx < GLOBAL_TOUR_CHAPTERS.length - 1 ? idx + 1 : idx))
          }, 900)
        }
      }
      audio.onerror = () => {
        setPlaying(false)
        setVoiceStatus('error')
      }

      try {
        await audio.play()
        setPlaying(true)
        setVoiceStatus('playing')
      } catch {
        setPlaying(false)
        setVoiceStatus('paused')
      }
    },
    [autoAdvance, muted],
  )

  // Pre-synthesized clip first (for zero-key static hosting), else live MiniMax TTS
  const speakLive = useCallback(
    async (text: string, hotspotId: string, chapterIdForPrebuilt?: string) => {
      setActiveHotspotId(hotspotId)
      const staticClip = manifest?.clips?.[hotspotId]
      if (staticClip) {
        cleanupBlob()
        await playAudioSource(assetUrl(`/audio/global-tour/${staticClip}`), speed, text, false)
        return
      }

      setVoiceStatus('synthesizing')
      cleanupBlob()

      try {
        const res = await fetch('/api/tour/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            text,
            chapterId: chapterIdForPrebuilt,
            speed: 1.0,
          }),
        })
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        const blob = await res.blob()
        const url = URL.createObjectURL(blob)
        blobUrlRef.current = url
        await playAudioSource(url, speed, text, false)
      } catch {
        setVoiceStatus('error')
        setActiveSubtitle(text)
      }
    },
    [manifest, playAudioSource, speed],
  )

  // Play main narration whenever chapterIndex changes after user starts
  useEffect(() => {
    if (!started) return
    setActiveHotspotId(null)
    const ch = GLOBAL_TOUR_CHAPTERS[chapterIndex]
    const expectedDur = manifest?.chapters[chapterIndex]?.durationSeconds ?? 40
    setDuration(expectedDur)
    cleanupBlob()
    void playAudioSource(assetUrl(`/audio/global-tour/${ch.id}.mp3`), speed, ch.narration, true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chapterIndex, started])

  // Sync mute & playback rate without restarting track
  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.muted = muted
      audioRef.current.playbackRate = speed
    }
  }, [muted, speed])

  useEffect(() => {
    return () => {
      if (autoAdvanceTimerRef.current !== null) {
        window.clearTimeout(autoAdvanceTimerRef.current)
      }
      if (audioRef.current) {
        audioRef.current.pause()
        audioRef.current.src = ''
      }
      cleanupBlob()
    }
  }, [])

  const togglePlay = async () => {
    if (!started) {
      setStarted(true)
      return
    }
    const audio = audioRef.current
    if (!audio) return
    if (playing) {
      audio.pause()
      setPlaying(false)
      setVoiceStatus('paused')
    } else {
      try {
        await audio.play()
        setPlaying(true)
        setVoiceStatus('playing')
      } catch {
        setVoiceStatus('error')
      }
    }
  }

  const jumpToChapter = (idx: number) => {
    setDrawerOpen(false)
    setChapterIndex(Math.max(0, Math.min(GLOBAL_TOUR_CHAPTERS.length - 1, idx)))
    if (!started) setStarted(true)
  }

  const jumpToAct = (act: TourActId) => {
    const firstIdx = GLOBAL_TOUR_CHAPTERS.findIndex((c) => c.act === act)
    if (firstIdx >= 0) jumpToChapter(firstIdx)
  }

  const handleSeek = (e: React.MouseEvent<HTMLDivElement>) => {
    const audio = audioRef.current
    if (!audio || !Number.isFinite(audio.duration) || audio.duration <= 0) return
    const rect = e.currentTarget.getBoundingClientRect()
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    audio.currentTime = ratio * audio.duration
  }

  const visibleProducts = useMemo(() => {
    if (chapter.productIds?.length) {
      return XUAN_HIGHLIGHT_PRODUCTS.filter((p) => chapter.productIds!.includes(p.id))
    }
    return XUAN_HIGHLIGHT_PRODUCTS.slice(0, 6)
  }, [chapter])

  const factoryIframeSrc = `${FACTORY_URL}${FACTORY_URL.includes('?') ? '&' : '?'}embedTour=1`

  const groupByAct = (act: TourActId) => GLOBAL_TOUR_CHAPTERS.filter((c) => c.act === act)

  return (
    <div className="gt-shell">
      {/* Top Bar */}
      <header className="gt-topbar">
        <div className="gt-brand">
          <BrandLogo variant="wordmark" />
          <div className="gt-brand-title">
            <strong>汇铭智造平台 · 全局在线导览</strong>
            <span>小洲云艺术创意园 2F 智能生产基地 × 玄系列硬件</span>
          </div>
        </div>

        <nav className="gt-act-stepper" aria-label="导览三大篇章">
          <button
            type="button"
            className={`gt-act-pill ${chapter.act === 'platform' ? 'is-active' : ''}`}
            onClick={() => jumpToAct('platform')}
          >
            <b>01</b> 智造平台系统
          </button>
          <button
            type="button"
            className={`gt-act-pill ${chapter.act === 'factory' ? 'is-active' : ''}`}
            onClick={() => jumpToAct('factory')}
          >
            <b>02</b> 汇铭生产基地（重点）
          </button>
          <button
            type="button"
            className={`gt-act-pill ${chapter.act === 'products' ? 'is-active' : ''}`}
            onClick={() => jumpToAct('products')}
          >
            <b>03</b> 玄系列硬件
          </button>
        </nav>

        <div className="gt-topbar-right">
          <div className="gt-voice-badge" title="MiniMax 实时语音引擎：Chinese_crisp_podcaster_nv1">
            <span className={`gt-eq-bars ${voiceStatus === 'playing' || voiceStatus === 'synthesizing' ? 'is-live' : ''}`}>
              <i />
              <i />
              <i />
            </span>
            <span>
              {voiceStatus === 'synthesizing'
                ? 'MiniMax 实时合成中…'
                : '播音员 · Chinese_crisp_podcaster_nv1'}
            </span>
          </div>
          <span className="gt-total-clock" title="全程累计讲解进度（严格控制在 15 分钟以内）">
            {formatMmSs(cumulativeElapsed)} / {formatMmSs(totalTourSeconds)}
          </span>
          <Link className="gt-exit-link" to="/lighthouse">
            灯塔验厂中心
          </Link>
          <Link className="gt-exit-link" to="/">
            返回平台首页
          </Link>
        </div>
      </header>

      {/* Main Stage */}
      <main className="gt-stage">
        {/* Persistent Live 3D Factory Stage (Active during Act 2) */}
        <section
          className={`gt-factory-stage ${chapter.act === 'factory' ? 'is-active' : ''}`}
          aria-hidden={chapter.act !== 'factory'}
        >
          <iframe
            ref={iframeRef}
            className="gt-factory-iframe"
            src={factoryIframeSrc}
            title="汇铭生产基地实时三维场景"
            allow="autoplay; fullscreen"
          />

          {chapter.act === 'factory' && (
            <div className="gt-factory-overlay-top">
              <div className="gt-mood-tray" role="group" aria-label="展厅氛围与快捷视角">
                {(['exhibition', 'cleanroom', 'twilight'] as const).map((mood) => (
                  <button
                    key={mood}
                    type="button"
                    className={`gt-mood-btn ${atmosphere === mood ? 'is-active' : ''}`}
                    onClick={() => {
                      setAtmosphere(mood)
                      postToFactory({ action: 'atmosphere', atmosphere: mood })
                    }}
                  >
                    {mood === 'exhibition' ? '展厅光影' : mood === 'cleanroom' ? '洁净白光' : '蓝调夜展'}
                  </button>
                ))}
                <button
                  type="button"
                  className="gt-mood-btn"
                  onClick={() => {
                    if (chapter.factoryCommand) postToFactory({ ...chapter.factoryCommand })
                  }}
                >
                  ↺ 复位机位
                </button>
              </div>

              <div className="gt-station-card-float">
                <div className="gt-kicker">
                  第 {String(chapter.order).padStart(2, '0')} / {GLOBAL_TOUR_CHAPTERS.length} 站 · {chapter.kicker}
                </div>
                <h2>{chapter.name}</h2>
                <p>{chapter.summary}</p>
                <div className="gt-metric-mini-grid">
                  {chapter.metrics.map((m) => (
                    <div key={m.label} className="gt-metric-mini">
                      <span>{m.label}</span>
                      <strong>{m.value}</strong>
                    </div>
                  ))}
                </div>
                <div className="gt-hotspot-list">
                  {chapter.hotspots.map((hs) => (
                    <button
                      key={hs.id}
                      type="button"
                      className={`gt-hotspot-btn ${activeHotspotId === hs.id ? 'is-active' : ''}`}
                      onClick={() => void speakLive(hs.liveSpeechText, hs.id)}
                      title={hs.detail}
                    >
                      <span>🔊 {hs.label}</span>
                      <small>实时语音解读</small>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </section>

        {/* Act 1: Platform Systems Overview & Interactive Inside-Page Walkthrough */}
        {chapter.act === 'platform' &&
          chapter.highlightModule &&
          chapter.highlightModule !== 'overview' && (() => {
            const modKey = chapter.highlightModule as SystemModuleKey
            const previewSpec = SYSTEM_PREVIEWS[modKey]
            const activeTab = previewSpec.tabs[activeSubTabIdx] ?? previewSpec.tabs[0]
            const showLiveFrame = !previewSpec.external && moduleViewMode === 'live'
            const moduleNavItems: { key: SystemModuleKey | 'overview'; label: string }[] = [
              { key: 'overview', label: '总览' },
              { key: 'manufacturing', label: '制造运营' },
              { key: 'erp', label: 'ERP 经营' },
              { key: 'wms', label: 'WMS 仓储' },
              { key: 'mes', label: '鸿云 MES' },
            ]

            return (
              <section className="gt-canvas-stage is-walkthrough" aria-label={`${previewSpec.title}页面导览`}>
                <div className="gt-container gt-module-stage">
                  <div className="gt-copy-panel gt-module-sidebar">
                    <div className="gt-module-pills" role="tablist" aria-label="平台模块切换">
                      {moduleNavItems.map((nav) => {
                        const targetIdx = GLOBAL_TOUR_CHAPTERS.findIndex((c) => c.highlightModule === nav.key)
                        return (
                          <button
                            key={nav.key}
                            type="button"
                            className={`gt-module-pill ${chapter.highlightModule === nav.key ? 'is-active' : ''}`}
                            onClick={() => {
                              if (targetIdx >= 0) jumpToChapter(targetIdx)
                            }}
                          >
                            {nav.label}
                          </button>
                        )
                      })}
                    </div>

                    <div className="gt-kicker">
                      第 {String(chapter.order).padStart(2, '0')} / {GLOBAL_TOUR_CHAPTERS.length} 站 · {chapter.kicker}
                    </div>
                    <h1 className="gt-module-title">{chapter.name}</h1>
                    <p className="gt-copy-summary">{chapter.summary}</p>

                    <div className="gt-metric-row">
                      {chapter.metrics.map((m) => (
                        <div key={m.label} className="gt-metric-box">
                          <span>{m.label}</span>
                          <strong>{m.value}</strong>
                        </div>
                      ))}
                    </div>

                    <div className="gt-hotspot-list">
                      {chapter.hotspots.map((hs) => (
                        <button
                          key={hs.id}
                          type="button"
                          className={`gt-hotspot-btn ${activeHotspotId === hs.id ? 'is-active' : ''}`}
                          onClick={() => void speakLive(hs.liveSpeechText, hs.id)}
                        >
                          <span>🔊 {hs.label}</span>
                          <small>实时语音</small>
                        </button>
                      ))}
                    </div>

                    <div className="gt-action-row">
                      <button
                        type="button"
                        className="gt-primary-btn"
                        onClick={() => jumpToChapter(chapterIndex + 1)}
                      >
                        {chapterIndex === 4 ? '进入三维生产基地 →' : `下一站：${GLOBAL_TOUR_CHAPTERS[chapterIndex + 1]?.name.split('：')[0]} →`}
                      </button>
                      <button
                        type="button"
                        className="gt-ghost-btn"
                        onClick={() => jumpToAct('factory')}
                      >
                        直达 3D 基地
                      </button>
                    </div>
                  </div>

                  <div className="gt-browser-frame">
                    <div className="gt-browser-bar">
                      <div className="gt-browser-meta">
                        <span className="gt-browser-dots" aria-hidden="true">
                          <i />
                          <i />
                          <i />
                        </span>
                        <span className="gt-browser-badge">{previewSpec.title}</span>
                        <code className="gt-browser-url">
                          {previewSpec.external ? '企业号 Htgx · 公司内网核心工位视图' : activeTab.route}
                        </code>
                      </div>

                      <div className="gt-browser-actions">
                        {!previewSpec.external && (
                          <div className="gt-mode-switch" role="group" aria-label="系统页面查看方式">
                            <button
                              type="button"
                              className={moduleViewMode === 'preview' ? 'is-active' : ''}
                              onClick={() => setModuleViewMode('preview')}
                            >
                              实景页面
                            </button>
                            <button
                              type="button"
                              className={moduleViewMode === 'live' ? 'is-active' : ''}
                              onClick={() => setModuleViewMode('live')}
                            >
                              实时交互
                            </button>
                          </div>
                        )}
                        <button
                          type="button"
                          className={`gt-mini-voice-btn ${activeHotspotId === activeTab.id ? 'is-active' : ''}`}
                          onClick={() => void speakLive(activeTab.liveSpeechText, activeTab.id)}
                        >
                          🔊 语音讲解本页
                        </button>
                        {previewSpec.external ? (
                          MES_URL ? (
                            <a
                              className="gt-open-tab-link"
                              href={MES_URL}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              内网访问 ↗
                            </a>
                          ) : (
                            <span className="gt-open-tab-link is-readonly">公司受控内网</span>
                          )
                        ) : (
                          <Link className="gt-open-tab-link" to={activeTab.route}>
                            全屏进入 →
                          </Link>
                        )}
                      </div>
                    </div>

                    <div className="gt-subtab-strip" role="tablist" aria-label={`${previewSpec.title}子功能页签`}>
                      {previewSpec.tabs.map((tab, idx) => (
                        <button
                          key={tab.id}
                          type="button"
                          role="tab"
                          aria-selected={idx === activeSubTabIdx}
                          className={`gt-subtab-btn ${idx === activeSubTabIdx ? 'is-active' : ''}`}
                          onClick={() => setActiveSubTabIdx(idx)}
                        >
                          {String(idx + 1).padStart(2, '0')} · {tab.label}
                        </button>
                      ))}
                    </div>

                    <div className="gt-screen-viewport">
                      {previewSpec.external ? (
                        <div className="gt-mes-board">
                          <div className="gt-mes-head">
                            <div>
                              <strong>鸿云 MES 生产执行系统 · 受控内网工作台仿真</strong>
                              <span>企业号 {MES_WORKBENCH_DATA.enterpriseCode} · 产线状态实时联锁映射</span>
                            </div>
                            <span className="gt-mes-status-pill">内网专网受控运行</span>
                          </div>

                          {activeTab.mesView === 'feeder' && (
                            <div className="gt-mes-table-wrap">
                              <table className="gt-mes-table">
                                <thead>
                                  <tr>
                                    <th>产线</th>
                                    <th>核心设备</th>
                                    <th>站位</th>
                                    <th>物料料号</th>
                                    <th>卷盘唯一条码</th>
                                    <th>防错状态</th>
                                    <th>校验时间</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {MES_WORKBENCH_DATA.feederChecks.map((row) => (
                                    <tr key={row.reelBarcode}>
                                      <td>{row.line}</td>
                                      <td>{row.machine}</td>
                                      <td><code>{row.slot}</code></td>
                                      <td><code>{row.partCode}</code></td>
                                      <td><code>{row.reelBarcode}</code></td>
                                      <td><span className="gt-mes-ok">{row.status}</span></td>
                                      <td>{row.time}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}

                          {activeTab.mesView === 'trace' && (
                            <div className="gt-mes-table-wrap">
                              <table className="gt-mes-table">
                                <thead>
                                  <tr>
                                    <th>制造工序</th>
                                    <th>绑定机台</th>
                                    <th>单板序列号</th>
                                    <th>单站节拍</th>
                                    <th>过站判定</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {MES_WORKBENCH_DATA.routeSteps.map((row) => (
                                    <tr key={row.step}>
                                      <td><strong>{row.step}</strong></td>
                                      <td>{row.equipment}</td>
                                      <td><code>{row.sn}</code></td>
                                      <td>{row.cycle}</td>
                                      <td><span className="gt-mes-ok">{row.result}</span></td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}

                          {activeTab.mesView === 'andon' && (
                            <div className="gt-mes-kpi-grid">
                              {MES_WORKBENCH_DATA.lineKpis.map((kpi) => (
                                <div key={kpi.label} className="gt-mes-kpi-card">
                                  <span>{kpi.label}</span>
                                  <strong>{kpi.value}</strong>
                                  <small>{kpi.note}</small>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      ) : showLiveFrame ? (
                        hasStaffToken ? (
                          <iframe
                            key={activeTab.route}
                            className="gt-live-iframe"
                            src={assetUrl(activeTab.route)}
                            title={`${previewSpec.title} - ${activeTab.label}`}
                          />
                        ) : (
                          <div className="gt-auth-guard-overlay">
                            {activeTab.screenshot && (
                              <img
                                className="gt-auth-guard-bg"
                                src={assetUrl(activeTab.screenshot)}
                                alt=""
                                aria-hidden="true"
                              />
                            )}
                            <div className="gt-auth-guard-card">
                              <strong>内部工作台需要员工授权会话</strong>
                              <p>您当前处于外部访客浏览模式，可直接查看「实景页面」高清截图，或先登录后进入可点击操作的实时系统页面。</p>
                              <div className="gt-action-row" style={{ justifyContent: 'center' }}>
                                <Link
                                  className="gt-primary-btn"
                                  to={`/wms/login?return=${encodeURIComponent(activeTab.route)}`}
                                >
                                  员工登录并打开实时系统 →
                                </Link>
                                <button
                                  type="button"
                                  className="gt-ghost-btn"
                                  onClick={() => setModuleViewMode('preview')}
                                >
                                  返回实景页面视图
                                </button>
                              </div>
                            </div>
                          </div>
                        )
                      ) : (
                        activeTab.screenshot ? (
                          <img
                            className="gt-screen-img"
                            src={assetUrl(activeTab.screenshot)}
                            alt={`${previewSpec.title} - ${activeTab.label}`}
                          />
                        ) : null
                      )}
                    </div>

                    <div className="gt-screen-caption">
                      <p>{activeTab.caption}</p>
                      <div className="gt-caption-tags">
                        {activeTab.highlights.map((item) => (
                          <span key={item}>{item}</span>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            )
          })()}

        {chapter.act === 'platform' && (!chapter.highlightModule || chapter.highlightModule === 'overview') && (
          <section className="gt-canvas-stage" aria-label="汇铭智造平台介绍">
            <div className="gt-container gt-hero-grid">
              <div className="gt-copy-panel">
                <div className="gt-kicker">
                  第 {String(chapter.order).padStart(2, '0')} / {GLOBAL_TOUR_CHAPTERS.length} 站 · {chapter.kicker}
                </div>
                <h1>{chapter.name}</h1>
                <p className="gt-copy-summary">{chapter.summary}</p>
                <div className="gt-metric-row">
                  {chapter.metrics.map((m) => (
                    <div key={m.label} className="gt-metric-box">
                      <span>{m.label}</span>
                      <strong>{m.value}</strong>
                    </div>
                  ))}
                </div>
                <div className="gt-hotspot-list">
                  {chapter.hotspots.map((hs) => (
                    <button
                      key={hs.id}
                      type="button"
                      className={`gt-hotspot-btn ${activeHotspotId === hs.id ? 'is-active' : ''}`}
                      onClick={() => void speakLive(hs.liveSpeechText, hs.id)}
                    >
                      <span>🔊 {hs.label}</span>
                      <small>实时语音</small>
                    </button>
                  ))}
                </div>
                <div className="gt-action-row">
                  <button
                    type="button"
                    className="gt-primary-btn"
                    onClick={() => jumpToChapter(chapterIndex + 1)}
                  >
                    进入四大系统页面巡礼 →
                  </button>
                  <button
                    type="button"
                    className="gt-ghost-btn"
                    onClick={() => jumpToAct('factory')}
                  >
                    直达三维生产基地
                  </button>
                </div>
              </div>

              <div className="gt-systems-grid">
                {SYSTEM_CARDS.map((sys) => {
                  const isActive = chapter.highlightModule === sys.key
                  const targetIdx = GLOBAL_TOUR_CHAPTERS.findIndex((c) => c.highlightModule === sys.key)
                  return (
                    <div
                      key={sys.key}
                      className={`gt-sys-card ${isActive ? 'is-active' : ''}`}
                      onClick={() => {
                        if (targetIdx >= 0) jumpToChapter(targetIdx)
                      }}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && targetIdx >= 0) jumpToChapter(targetIdx)
                      }}
                    >
                      <div className="gt-sys-head">
                        <span className="gt-sys-tag">{sys.badge}</span>
                      </div>
                      <h3>{sys.name}</h3>
                      <p>{sys.desc}</p>
                      <div className="gt-sys-foot">
                        <span>点击展开内部界面与讲解</span>
                        {sys.external ? (
                          MES_URL ? (
                            <a
                              href={sys.route}
                              target="_blank"
                              rel="noopener noreferrer"
                              onClick={(e) => e.stopPropagation()}
                            >
                              打开内网系统 ↗
                            </a>
                          ) : (
                            <span>查看工位视图 →</span>
                          )
                        ) : (
                          <Link to={sys.route} onClick={(e) => e.stopPropagation()}>
                            体验工作台 →
                          </Link>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </section>
        )}

        {/* Act 3: Xuan Series Hardware Spotlight */}
        {chapter.act === 'products' && (
          <section className="gt-canvas-stage" aria-label="玄系列硬件展示">
            <div className="gt-container gt-hero-grid">
              <div className="gt-copy-panel">
                <div className="gt-kicker">
                  第 {String(chapter.order).padStart(2, '0')} / {GLOBAL_TOUR_CHAPTERS.length} 站 · {chapter.kicker}
                </div>
                <h1>{chapter.name}</h1>
                <p className="gt-copy-summary">{chapter.summary}</p>
                <div className="gt-metric-row">
                  {chapter.metrics.map((m) => (
                    <div key={m.label} className="gt-metric-box">
                      <span>{m.label}</span>
                      <strong>{m.value}</strong>
                    </div>
                  ))}
                </div>
                <div className="gt-hotspot-list">
                  {chapter.hotspots.map((hs) => (
                    <button
                      key={hs.id}
                      type="button"
                      className={`gt-hotspot-btn ${activeHotspotId === hs.id ? 'is-active' : ''}`}
                      onClick={() => void speakLive(hs.liveSpeechText, hs.id)}
                    >
                      <span>{hs.label}</span>
                      <small>MiniMax 实时语音</small>
                    </button>
                  ))}
                </div>
                <div className="gt-action-row">
                  <a
                    className="gt-primary-btn"
                    href={`${FACTORY_URL}${FACTORY_URL.includes('?') ? '&' : '?'}view=products`}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    查阅完整 39 款玄系列产品册 ↗
                  </a>
                  <button
                    type="button"
                    className="gt-ghost-btn"
                    onClick={() => jumpToAct('factory')}
                  >
                    回看三维生产基地
                  </button>
                </div>
              </div>

              <div>
                {chapter.productSpotlight === 'overview' || chapter.productSpotlight === 'summary' ? (
                  <div className="gt-series-matrix">
                    {XUAN_SERIES_MATRIX.map((item) => (
                      <div
                        key={item.family}
                        className={`gt-series-tile ${item.family === '玄铭' ? 'is-focus' : ''}`}
                      >
                        <strong>
                          <span>{item.family}系列</span>
                          <em>{item.count} 款产品</em>
                        </strong>
                        <p>{item.focus}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className={`gt-products-grid ${visibleProducts.length > 2 ? 'is-four' : ''}`}>
                    {visibleProducts.map((prod: XuanShowcaseItem) => (
                      <article key={prod.id} className="gt-product-card">
                        <div className="gt-product-thumb">
                          <img src={assetUrl(prod.image)} alt={prod.name} />
                        </div>
                        <div className="gt-product-info">
                          <div className="gt-product-model">
                            {prod.family} · {prod.model}
                          </div>
                          <h3>{prod.name}</h3>
                          <p>{prod.intro}</p>
                          <div className="gt-tag-wrap">
                            {prod.tags.slice(0, 3).map((tag) => (
                              <span key={tag}>{tag}</span>
                            ))}
                          </div>
                          <button
                            type="button"
                            className="gt-speak-chip"
                            onClick={() =>
                              void speakLive(
                                `${prod.family}${prod.name}，型号 ${prod.model}。${prod.intro} 核心特性包括：${prod.tags.join('、')}。`,
                                `prod-${prod.id}`,
                              )
                            }
                          >
                            🔊 实时语音介绍该型号
                          </button>
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </section>
        )}
      </main>

      {/* Chapter Drawer */}
      {drawerOpen && (
        <section className="gt-drawer" aria-label="全部 18 站导览目录">
          <div className="gt-drawer-grid">
            <div className="gt-drawer-col">
              <h4>第一篇章 · 汇铭智造平台（5 站）</h4>
              {groupByAct('platform').map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`gt-drawer-item ${item.order - 1 === chapterIndex ? 'is-active' : ''}`}
                  onClick={() => jumpToChapter(item.order - 1)}
                >
                  <span>
                    {String(item.order).padStart(2, '0')} · {item.name}
                  </span>
                </button>
              ))}
            </div>
            <div className="gt-drawer-col">
              <h4>第二篇章 · 汇铭生产基地三维巡礼（9 站）</h4>
              {groupByAct('factory').map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`gt-drawer-item ${item.order - 1 === chapterIndex ? 'is-active' : ''}`}
                  onClick={() => jumpToChapter(item.order - 1)}
                >
                  <span>
                    {String(item.order).padStart(2, '0')} · {item.name}
                  </span>
                </button>
              ))}
            </div>
            <div className="gt-drawer-col">
              <h4>第三篇章 · 玄系列硬件矩阵（4 站）</h4>
              {groupByAct('products').map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`gt-drawer-item ${item.order - 1 === chapterIndex ? 'is-active' : ''}`}
                  onClick={() => jumpToChapter(item.order - 1)}
                >
                  <span>
                    {String(item.order).padStart(2, '0')} · {item.name}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </section>
      )}

      {/* Bottom Cinema Conductor Dock */}
      <footer className="gt-dock">
        {showSubtitle && (
          <div className="gt-subtitle-strip" role="status">
            <b>
              {String(chapter.order).padStart(2, '0')}/{GLOBAL_TOUR_CHAPTERS.length}
            </b>
            {activeSubtitle}
          </div>
        )}
        <div className="gt-controls-row">
          <div className="gt-transport">
            <button
              type="button"
              className="gt-btn"
              disabled={chapterIndex === 0}
              onClick={() => jumpToChapter(chapterIndex - 1)}
            >
              ← 上一站
            </button>
            <button type="button" className="gt-btn is-play" onClick={() => void togglePlay()}>
              {playing ? 'Ⅱ 暂停讲解' : started ? '▶ 继续讲解' : '▶ 开始语音导览'}
            </button>
            <button
              type="button"
              className="gt-btn"
              disabled={chapterIndex === GLOBAL_TOUR_CHAPTERS.length - 1}
              onClick={() => jumpToChapter(chapterIndex + 1)}
            >
              下一站 →
            </button>
          </div>

          <div className="gt-progress-wrap">
            <span className="gt-chapter-label">{chapter.name}</span>
            <div className="gt-progress-bar" onClick={handleSeek} title="点击进度条跳转当前站播放位置">
              <span style={{ width: `${Math.min(100, (elapsed / Math.max(1, duration)) * 100)}%` }} />
            </div>
            <span className="gt-time-mono">
              {formatMmSs(elapsed)} / {formatMmSs(duration)}
            </span>
          </div>

          <div className="gt-options-group">
            <button
              type="button"
              className="gt-btn"
              onClick={() => setSpeed((s) => (s === 1.0 ? 1.15 : s === 1.15 ? 1.25 : 1.0))}
              title="切换播音倍速"
            >
              {speed}×
            </button>
            <button
              type="button"
              className="gt-btn"
              onClick={() => setMuted((m) => !m)}
            >
              {muted ? '🔇 静音' : '🔊 声音'}
            </button>
            <button
              type="button"
              className="gt-btn"
              onClick={() => setAutoAdvance((a) => !a)}
              title="开启后本站播完自动推进下一站"
            >
              {autoAdvance ? '连播: 开' : '连播: 关'}
            </button>
            <button
              type="button"
              className="gt-btn"
              onClick={() => setShowSubtitle((s) => !s)}
            >
              {showSubtitle ? '字幕: 开' : '字幕: 关'}
            </button>
            <button
              type="button"
              className="gt-btn"
              onClick={() => setDrawerOpen((o) => !o)}
            >
              目录 (18站) {drawerOpen ? '▾' : '▴'}
            </button>
          </div>
        </div>
      </footer>

      {/* One-Click Audio Unlock Welcome Modal */}
      {!started && (
        <div className="gt-welcome-backdrop" role="dialog" aria-modal="true" aria-label="开启全局在线导览">
          <div className="gt-welcome-card">
            <div className="gt-kicker">HUIMING INTELLIGENT MANUFACTURING · ONLINE GUIDED TOUR</div>
            <h1>汇铭智造平台 · 全局在线语音导览</h1>
            <p>
              全程约 <strong>{Math.ceil(totalTourSeconds / 60)} 分钟</strong>（控制在 15 分钟以内），由 MiniMax 专业女声全程实时导览：
              依次带您实景浏览四大业务中枢功能页面、一比一三维生产基地现场，以及玄系列核心通信装备，助力合作伙伴远程高效完成规范化智造核验。
            </p>
            <div className="gt-welcome-pillars">
              <div>
                <strong>01 · 四大业务中枢（5 站）</strong>
                <span>制造运营中心 · ERP · WMS · 鸿云 MES 实景</span>
              </div>
              <div>
                <strong>02 · 汇铭生产基地（9 站）</strong>
                <span>44.3m 双线 SMT · 76 设备 · 西翼实验室实时三维</span>
              </div>
              <div>
                <strong>03 · 玄系列硬件（4 站）</strong>
                <span>二/三层工业交换机 · 四大形态双模通信模块</span>
              </div>
            </div>
            <div className="gt-action-row" style={{ justifyContent: 'center' }}>
              <button type="button" className="gt-primary-btn" onClick={() => setStarted(true)}>
                ▶ 开启语音导览（约 {Math.ceil(totalTourSeconds / 60)} 分钟）
              </button>
              <button
                type="button"
                className="gt-ghost-btn"
                onClick={() => {
                  setStarted(true)
                  setMuted(true)
                }}
              >
                静音浏览模式
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
