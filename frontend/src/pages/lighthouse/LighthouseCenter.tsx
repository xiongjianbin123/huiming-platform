import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import BrandLogo from '../../components/common/BrandLogo'
import { assetUrl, platformApps } from '../../config/platform'
import {
  DATA_BOUNDARY_LEGEND,
  ECOSYSTEM_ASSETS,
  ECOSYSTEM_CATEGORY_LABELS,
  EXECUTIVE_BRIEF_CLIP,
  FAILURE_DRILLS,
  GOLDEN_THREAD_PRODUCTS,
  HOST_XRAY_PRESETS,
  QUALITY_GATES,
  type DataBasisTag,
  type EcosystemCategory,
} from './lighthouseData'
import type { FactoryEmbedCommand } from '../tour/tourScript'
import './LighthouseCenter.css'

const FACTORY_URL = platformApps.find((app) => app.id === 'factory')!.href

interface LighthouseManifest {
  clips: Record<string, { file: string; bytes: number; durationSeconds?: number }>
}

type MainTab = 'golden' | 'gates' | 'ecosystem' | 'host'

const BASIS_LABEL: Record<DataBasisTag, string> = {
  'real-ledger': '实测/台账真实',
  'demo-simulation': '流程推演样板',
  'public-sanitized': '公网受控脱敏',
}

export default function LighthouseCenter() {
  const [activeTab, setActiveTab] = useState<MainTab>('golden')
  const [selectedProdIdx, setSelectedProdIdx] = useState(0)
  const [selectedStageIdx, setSelectedStageIdx] = useState(0)
  const [autoRunningThread, setAutoRunningThread] = useState(false)

  const [activeDrillId, setActiveDrillId] = useState(FAILURE_DRILLS[0].id)
  const [drillStepCount, setDrillStepCount] = useState(0)
  const [drillRunning, setDrillRunning] = useState(false)

  const [ecoCategory, setEcoCategory] = useState<EcosystemCategory>('all')
  const [focusedEquipment, setFocusedEquipment] = useState<string>('SZ-PROD-004')
  const [atmosphere, setAtmosphere] = useState<'exhibition' | 'cleanroom' | 'twilight'>('exhibition')
  const [receptionMode, setReceptionMode] = useState(false)

  const [activeXrayId, setActiveXrayId] = useState(HOST_XRAY_PRESETS[0].id)
  const [manifest, setManifest] = useState<LighthouseManifest | null>(null)
  const [playingClipId, setPlayingClipId] = useState<string | null>(null)
  const [isPlaying, setIsPlaying] = useState(false)
  const [muted, setMuted] = useState(false)
  const [subtitle, setSubtitle] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const [duration, setDuration] = useState(0)

  const iframeRef = useRef<HTMLIFrameElement | null>(null)
  const factoryReadyRef = useRef(false)
  const pendingCmdRef = useRef<Record<string, unknown> | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const threadTimerRef = useRef<number | null>(null)
  const drillTimerRef = useRef<number | null>(null)

  const product = GOLDEN_THREAD_PRODUCTS[selectedProdIdx]
  const stage = product.stages[selectedStageIdx] ?? product.stages[0]
  const activeDrill = useMemo(
    () => FAILURE_DRILLS.find((d) => d.id === activeDrillId) ?? FAILURE_DRILLS[0],
    [activeDrillId],
  )
  const filteredEcoAssets = useMemo(
    () => (ecoCategory === 'all' ? ECOSYSTEM_ASSETS : ECOSYSTEM_ASSETS.filter((a) => a.category === ecoCategory)),
    [ecoCategory],
  )
  const activeXray = useMemo(
    () => HOST_XRAY_PRESETS.find((x) => x.id === activeXrayId) ?? HOST_XRAY_PRESETS[0],
    [activeXrayId],
  )

  useEffect(() => {
    document.body.classList.add('hm-lighthouse-body')
    return () => document.body.classList.remove('hm-lighthouse-body')
  }, [])

  useEffect(() => {
    let active = true
    fetch(assetUrl('/audio/lighthouse/manifest.json'))
      .then((r) => (r.ok ? r.json() : null))
      .then((data: LighthouseManifest | null) => {
        if (active && data) setManifest(data)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const postToFactory = useCallback((cmd: FactoryEmbedCommand) => {
    const frame = iframeRef.current?.contentWindow
    if (cmd.equipmentId) setFocusedEquipment(cmd.equipmentId)
    else if (cmd.action === 'overview') setFocusedEquipment('全景俯瞰')
    if (cmd.atmosphere) setAtmosphere(cmd.atmosphere)
    if (!frame || !factoryReadyRef.current) {
      pendingCmdRef.current = { ...cmd }
      return
    }
    frame.postMessage({ type: 'HM_GLOBAL_TOUR_CMD', ...cmd }, '*')
  }, [])

  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.data?.type === 'HM_FACTORY_READY') {
        factoryReadyRef.current = true
        const initial = pendingCmdRef.current ?? { ...product.stages[0].factoryCommand }
        iframeRef.current?.contentWindow?.postMessage({ type: 'HM_GLOBAL_TOUR_CMD', ...initial }, '*')
        pendingCmdRef.current = null
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [product])

  // Sync 3D viewport when switching stages inside Golden Thread
  useEffect(() => {
    if (activeTab === 'golden') {
      postToFactory(stage.factoryCommand)
    }
  }, [activeTab, stage, postToFactory])

  const stopAudio = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause()
    }
    setIsPlaying(false)
  }, [])

  const playClip = useCallback(
    async (clipId: string, text: string, onEnd?: () => void) => {
      if (!audioRef.current) audioRef.current = new Audio()
      const audio = audioRef.current
      audio.pause()
      const file = manifest?.clips?.[clipId]?.file || `${clipId}.mp3`
      audio.src = assetUrl(`/audio/lighthouse/${file}`)
      audio.muted = muted
      setPlayingClipId(clipId)
      setSubtitle(text)
      setElapsed(0)
      setDuration(manifest?.clips?.[clipId]?.durationSeconds ?? 20)

      audio.onloadedmetadata = () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0) setDuration(audio.duration)
      }
      audio.ontimeupdate = () => setElapsed(audio.currentTime || 0)
      audio.onended = () => {
        setIsPlaying(false)
        onEnd?.()
      }
      audio.onerror = () => setIsPlaying(false)

      try {
        await audio.play()
        setIsPlaying(true)
      } catch {
        setIsPlaying(false)
      }
    },
    [manifest, muted],
  )

  useEffect(() => {
    if (audioRef.current) audioRef.current.muted = muted
  }, [muted])

  useEffect(() => {
    return () => {
      if (threadTimerRef.current !== null) window.clearTimeout(threadTimerRef.current)
      if (drillTimerRef.current !== null) window.clearInterval(drillTimerRef.current)
      if (audioRef.current) {
        audioRef.current.pause()
        audioRef.current.src = ''
      }
    }
  }, [])

  // Auto-play Golden Thread 8-stage walkthrough
  const startGoldenThreadAuto = () => {
    if (autoRunningThread) {
      setAutoRunningThread(false)
      if (threadTimerRef.current !== null) window.clearTimeout(threadTimerRef.current)
      stopAudio()
      return
    }
    setAutoRunningThread(true)
    const runStage = (idx: number) => {
      setSelectedStageIdx(idx)
      const st = product.stages[idx]
      postToFactory(st.factoryCommand)
      void playClip(st.id, st.voiceText, () => {
        if (idx < product.stages.length - 1) {
          threadTimerRef.current = window.setTimeout(() => runStage(idx + 1), 800)
        } else {
          setAutoRunningThread(false)
        }
      })
    }
    runStage(selectedStageIdx)
  }

  // Trigger interactive Failure Interception Drill
  const runFailureDrill = (drillId: typeof activeDrillId) => {
    if (drillTimerRef.current !== null) window.clearInterval(drillTimerRef.current)
    const drill = FAILURE_DRILLS.find((d) => d.id === drillId) ?? FAILURE_DRILLS[0]
    setActiveDrillId(drill.id)
    setDrillStepCount(1)
    setDrillRunning(true)
    postToFactory(drill.factoryCommand)
    void playClip(drill.id, drill.voiceText)

    let count = 1
    drillTimerRef.current = window.setInterval(() => {
      count += 1
      setDrillStepCount(count)
      if (count >= drill.chainSteps.length) {
        if (drillTimerRef.current !== null) window.clearInterval(drillTimerRef.current)
        drillTimerRef.current = null
        setDrillRunning(false)
      }
    }, 950)
  }

  const factoryIframeSrc = `${FACTORY_URL}${FACTORY_URL.includes('?') ? '&' : '?'}embedTour=1`

  const formatSec = (s: number) => {
    const safe = Math.max(0, Math.round(s))
    return `${String(Math.floor(safe / 60)).padStart(2, '0')}:${String(safe % 60).padStart(2, '0')}`
  }

  return (
    <div className={`lh-shell ${receptionMode ? 'is-reception' : ''}`}>
      {/* Executive Top Header */}
      <header className="lh-header">
        <div className="lh-brand">
          <BrandLogo variant="wordmark" />
          <div className="lh-brand-copy">
            <strong>汇铭灯塔级透明制造中心</strong>
            <span>产研测一体化 · 可核验质量闭环 · 远程与现场双模式验厂</span>
          </div>
        </div>

        <nav className="lh-tabs" aria-label="灯塔级展示核心维度">
          {(
            [
              { id: 'golden', code: '01', label: '单品黄金主线' },
              { id: 'gates', code: '02', label: '五道质量防线' },
              { id: 'ecosystem', code: '03', label: '产研测生态图谱' },
              { id: 'host', code: '04', label: '现场接待透视台' },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              className={`lh-tab ${activeTab === t.id ? 'is-active' : ''}`}
              onClick={() => {
                setAutoRunningThread(false)
                setActiveTab(t.id)
                if (t.id === 'host') postToFactory(activeXray.factoryCommand)
                if (t.id === 'gates') postToFactory(activeDrill.factoryCommand)
                if (t.id === 'ecosystem') postToFactory({ action: 'overview', atmosphere: 'exhibition' })
              }}
            >
              <b>{t.code}</b>
              <span>{t.label}</span>
            </button>
          ))}
        </nav>

        <div className="lh-header-actions">
          <button
            type="button"
            className="lh-brief-btn"
            onClick={() => void playClip(EXECUTIVE_BRIEF_CLIP.id, EXECUTIVE_BRIEF_CLIP.voiceText)}
            title="播放 1 分钟高管核心竞争力摘要"
          >
            🔊 高管速览
          </button>
          <button
            type="button"
            className={`lh-ghost-chip ${receptionMode ? 'is-active' : ''}`}
            onClick={() => setReceptionMode((v) => !v)}
          >
            {receptionMode ? '退出大屏模式' : '展厅大屏'}
          </button>
          {!receptionMode && (
            <>
              <Link className="lh-ghost-chip" to="/tour">
                语音导览
              </Link>
              <Link className="lh-ghost-chip" to="/">
                首页
              </Link>
            </>
          )}
        </div>
      </header>

      {/* Main Split Workspace */}
      <main className="lh-workspace">
        {/* Left Interactive Evidence Rail */}
        <section className="lh-panel" aria-label="灯塔证据与互动演练面板">
          {/* TAB 1: Golden Thread Product Lifecycle */}
          {activeTab === 'golden' && (
            <div className="lh-pane">
              <div className="lh-pane-head">
                <div>
                  <div className="lh-kicker">GOLDEN THREAD · 一物一码全生命周期溯源</div>
                  <h1>一块工业级产品，如何零缺陷诞生？</h1>
                </div>
                <button
                  type="button"
                  className={`lh-primary-btn ${autoRunningThread ? 'is-running' : ''}`}
                  onClick={startGoldenThreadAuto}
                >
                  {autoRunningThread ? '■ 停止全链演练' : '▶ 自动演练全链路'}
                </button>
              </div>

              <div className="lh-product-selector" role="tablist" aria-label="选择明星样板产品">
                {GOLDEN_THREAD_PRODUCTS.map((p, idx) => (
                  <button
                    key={p.id}
                    type="button"
                    role="tab"
                    aria-selected={idx === selectedProdIdx}
                    className={`lh-prod-pill ${idx === selectedProdIdx ? 'is-active' : ''}`}
                    onClick={() => {
                      setAutoRunningThread(false)
                      setSelectedProdIdx(idx)
                      setSelectedStageIdx(0)
                    }}
                  >
                    <img src={assetUrl(p.image)} alt={p.name} />
                    <div>
                      <strong>{p.id}</strong>
                      <span>{p.id === 'D-SM-DW-HTGX' ? '双模通信模块' : p.name}</span>
                    </div>
                  </button>
                ))}
              </div>

              <div className="lh-sn-strip">
                <span>
                  演示样板单板序列号：<code>{product.demoSn}</code>
                </span>
                <em className="lh-basis-badge is-demo-simulation">流程推演样板</em>
              </div>

              <div className="lh-timeline-grid" role="list" aria-label="8 步黄金制造主线">
                {product.stages.map((st, idx) => (
                  <button
                    key={st.id}
                    type="button"
                    className={`lh-step-node ${idx === selectedStageIdx ? 'is-active' : ''} ${idx < selectedStageIdx ? 'is-done' : ''}`}
                    onClick={() => {
                      setAutoRunningThread(false)
                      setSelectedStageIdx(idx)
                    }}
                  >
                    <b>0{st.order}</b>
                    <span>{st.shortLabel}</span>
                  </button>
                ))}
              </div>

              <article className="lh-evidence-card">
                <header>
                  <div>
                    <div className="lh-card-meta">
                      <span>阶段 0{stage.order} / 08</span>
                      <span>负责系统：{stage.systemOwner}</span>
                      <span>工序：{stage.sopCode}</span>
                    </div>
                    <h2>{stage.stageTitle}</h2>
                  </div>
                  <em className={`lh-basis-badge is-${stage.basis}`}>{BASIS_LABEL[stage.basis]}</em>
                </header>

                <div className="lh-evidence-block">
                  <strong>真实装备与图纸依据</strong>
                  <p>{stage.realLedgerSpec}</p>
                </div>

                <div className="lh-evidence-block is-mint">
                  <strong>关键控制与检验证据（演示基线）</strong>
                  <p>{stage.demoInspectionEvidence}</p>
                </div>

                <div className="lh-trust-callout">
                  <b>信任背书价值：</b>
                  <span>{stage.whyItBuildsTrust}</span>
                </div>

                <div className="lh-eq-chip-row">
                  {stage.equipmentIds.map((id) => (
                    <button
                      key={id}
                      type="button"
                      className={`lh-eq-tag ${focusedEquipment === id ? 'is-active' : ''}`}
                      onClick={() => postToFactory({ action: 'equipment', equipmentId: id })}
                    >
                      ◎ {id}
                    </button>
                  ))}
                </div>

                <div className="lh-card-actions">
                  <button
                    type="button"
                    className="lh-voice-btn"
                    onClick={() => void playClip(stage.id, stage.voiceText)}
                  >
                    🔊 语音解读此工序
                  </button>
                  <div className="lh-step-nav">
                    <button
                      type="button"
                      disabled={selectedStageIdx === 0}
                      onClick={() => setSelectedStageIdx((i) => Math.max(0, i - 1))}
                    >
                      ← 上一步
                    </button>
                    <button
                      type="button"
                      disabled={selectedStageIdx === product.stages.length - 1}
                      onClick={() => setSelectedStageIdx((i) => Math.min(product.stages.length - 1, i + 1))}
                    >
                      下一步 →
                    </button>
                  </div>
                </div>
              </article>
            </div>
          )}

          {/* TAB 2: 5 Quality Defense Gates & Failure Drills */}
          {activeTab === 'gates' && (
            <div className="lh-pane">
              <div className="lh-pane-head">
                <div>
                  <div className="lh-kicker">QUALITY INTERCEPTION · 五道防流出质量防线</div>
                  <h1>异常发生时，如何确保零缺陷流出？</h1>
                </div>
                <em className="lh-basis-badge is-demo-simulation">交互拦截推演</em>
              </div>

              <div className="lh-gates-strip">
                {QUALITY_GATES.map((g) => (
                  <div key={g.step} className="lh-gate-box">
                    <small>{g.step}</small>
                    <strong>{g.title}</strong>
                    <span>{g.system}</span>
                    <em>{g.defenseKey}</em>
                  </div>
                ))}
              </div>

              <div className="lh-drill-picker">
                {FAILURE_DRILLS.map((drill) => (
                  <button
                    key={drill.id}
                    type="button"
                    className={`lh-drill-btn ${activeDrillId === drill.id ? 'is-active' : ''}`}
                    onClick={() => runFailureDrill(drill.id)}
                  >
                    <b>{drill.severity}</b>
                    <span>{drill.label}</span>
                  </button>
                ))}
              </div>

              <div className="lh-drill-console">
                <header>
                  <div>
                    <div className="lh-card-meta">
                      <span>异常场景触发</span>
                      <span>关联机台：{activeDrill.equipmentId}</span>
                    </div>
                    <h2>{activeDrill.triggerSummary}</h2>
                  </div>
                  <button
                    type="button"
                    className="lh-primary-btn is-compact"
                    onClick={() => runFailureDrill(activeDrill.id)}
                  >
                    {drillRunning ? '推演联动中…' : '↻ 重新触发推演'}
                  </button>
                </header>

                <div className="lh-cascade-list">
                  {activeDrill.chainSteps.map((step, idx) => {
                    const visible = drillStepCount === 0 || idx < drillStepCount
                    return (
                      <div key={step.t} className={`lh-cascade-row ${visible ? 'is-live' : 'is-waiting'}`}>
                        <time>{step.t}</time>
                        <div className="lh-cascade-body">
                          <strong>
                            <em>{step.system}</em> {step.action}
                          </strong>
                          <small>{step.evidenceRecord}</small>
                        </div>
                      </div>
                    )
                  })}
                </div>

                <div className="lh-drill-footer">
                  <span className="lh-outcome-pill">✓ {activeDrill.outcomeBadge}</span>
                  <div className="lh-card-actions">
                    <button
                      type="button"
                      className="lh-voice-btn"
                      onClick={() => void playClip(activeDrill.id, activeDrill.voiceText)}
                    >
                      🔊 语音解读
                    </button>
                    <Link className="lh-link-btn" to={activeDrill.targetSystemRoute}>
                      {activeDrill.targetSystemLabel} →
                    </Link>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: Full-Stack Ecosystem Atlas */}
          {activeTab === 'ecosystem' && (
            <div className="lh-pane">
              <div className="lh-pane-head">
                <div>
                  <div className="lh-kicker">ECOSYSTEM ATLAS · 产研测一体化真实能力矩阵</div>
                  <h1>紧凑场地，全栈配置：76 台真实装备直达</h1>
                </div>
                <em className="lh-basis-badge is-real-ledger">台账实测清单</em>
              </div>

              <div className="lh-eco-stats">
                <div>
                  <strong>42 <small>台</small></strong>
                  <span>精密制造与涂覆装备</span>
                  <p>双线 SMT · 波峰焊 · 自动三防 · 清洁治具</p>
                </div>
                <div>
                  <strong>34 <small>台</small></strong>
                  <span>在线检验与西翼实验室</span>
                  <p>SPI/AOI/X-Ray · 电力 EMC · 环境老化 · 射频</p>
                </div>
                <div>
                  <strong>4 <small>系统</small></strong>
                  <span>全链协同与阳光交付</span>
                  <p>ERP · WMS · 鸿云 MES · 制造运营中心</p>
                </div>
              </div>

              <div className="lh-eco-filters" role="tablist" aria-label="按专业能力筛选设备">
                {(Object.keys(ECOSYSTEM_CATEGORY_LABELS) as EcosystemCategory[]).map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    className={`lh-filter-chip ${ecoCategory === cat ? 'is-active' : ''}`}
                    onClick={() => setEcoCategory(cat)}
                  >
                    {ECOSYSTEM_CATEGORY_LABELS[cat]}
                  </button>
                ))}
              </div>

              <div className="lh-asset-grid">
                {filteredEcoAssets.map((asset) => (
                  <button
                    key={asset.id}
                    type="button"
                    className={`lh-asset-card ${focusedEquipment === asset.id ? 'is-active' : ''}`}
                    onClick={() => postToFactory(asset.factoryCommand)}
                  >
                    <div className="lh-asset-top">
                      <code>{asset.id}</code>
                      <span>{asset.model}</span>
                    </div>
                    <strong>{asset.name}</strong>
                    <p>{asset.capability}</p>
                    <small>点击在右侧三维车间聚焦 →</small>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* TAB 4: On-Site Reception & Physical-to-Digital X-Ray Host Deck */}
          {activeTab === 'host' && (
            <div className="lh-pane">
              <div className="lh-pane-head">
                <div>
                  <div className="lh-kicker">RECEPTION HOST DECK · 现场接待与云端透视控制台</div>
                  <h1>走到哪台设备前，一键打开数字透视</h1>
                </div>
              </div>

              <div className="lh-quick-scripts">
                <button
                  type="button"
                  onClick={() => void playClip(EXECUTIVE_BRIEF_CLIP.id, EXECUTIVE_BRIEF_CLIP.voiceText)}
                >
                  <strong>高管速览 · 1 分钟</strong>
                  <span>产研测 · 数字防呆 · 产品背书</span>
                </button>
                <Link to="/tour">
                  <strong>8 分钟全景语音导览</strong>
                  <span>18 站自动飞镜 + 全系统演练</span>
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setActiveTab('golden')
                    setSelectedStageIdx(0)
                  }}
                >
                  <strong>单品黄金主线</strong>
                  <span>交换机 / 双模模块溯源</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setActiveTab('gates')
                    runFailureDrill('drill-feeder')
                  }}
                >
                  <strong>现场拦截演练</strong>
                  <span>演示错料 / 少锡 / 隔离</span>
                </button>
              </div>

              <div className="lh-sub-heading">
                <h3>关键工位 3D 数字透视直达</h3>
                <span>点击打开右侧单机 360° 暗棚或实时工位视角</span>
              </div>
              <div className="lh-xray-grid">
                {HOST_XRAY_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className={`lh-xray-card ${activeXrayId === preset.id ? 'is-active' : ''}`}
                    onClick={() => {
                      setActiveXrayId(preset.id)
                      postToFactory(preset.factoryCommand)
                      void playClip(preset.id, preset.voiceText)
                    }}
                  >
                    <small>{preset.zoneLabel}</small>
                    <strong>{preset.title}</strong>
                    <span>{preset.highlight}</span>
                    <p>{preset.principle}</p>
                  </button>
                ))}
              </div>

              <div className="lh-honesty-panel">
                <div className="lh-honesty-head">
                  <strong>灯塔级数据诚实声明与交付空间</strong>
                  <Link className="lh-link-btn" to="/customer">
                    客户交付空间入口 →
                  </Link>
                </div>
                <div className="lh-honesty-grid">
                  {DATA_BOUNDARY_LEGEND.map((item) => (
                    <div key={item.tag}>
                      <em className={`lh-basis-badge is-${item.tag}`}>{item.label}</em>
                      <p>{item.description}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </section>

        {/* Right Persistent Live 3D Factory Viewport */}
        <section className="lh-factory-pane" aria-label="实时三维智能生产基地联动视图">
          <div className="lh-factory-hud">
            <span className="lh-focus-pill">
              <i /> 聚焦装备：<code>{focusedEquipment}</code>
            </span>
            <div className="lh-mood-group" role="group" aria-label="展厅光照氛围">
              {(['exhibition', 'cleanroom', 'twilight'] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  className={atmosphere === m ? 'is-active' : ''}
                  onClick={() => postToFactory({ action: 'atmosphere', atmosphere: m })}
                >
                  {m === 'exhibition' ? '展厅光影' : m === 'cleanroom' ? '洁净白光' : '蓝调夜展'}
                </button>
              ))}
              <button
                type="button"
                onClick={() => {
                  setFocusedEquipment('全景俯瞰')
                  postToFactory({ action: 'overview', atmosphere: 'exhibition' })
                }}
              >
                ↺ 全景
              </button>
            </div>
          </div>

          <iframe
            ref={iframeRef}
            className="lh-factory-iframe"
            src={factoryIframeSrc}
            title="汇铭生产基地实时三维孪生视图"
            allow="autoplay; fullscreen"
          />

          <div className="lh-factory-hint">
            支持鼠标拖拽旋转 / 滚轮缩放 · 所有设备均依据小洲云 2F 施工图按实际尺度建模（76 台实账装备）
          </div>
        </section>
      </main>

      {/* Sleek Bottom Audio Strip (only active when a voice clip has been triggered) */}
      {playingClipId && (
        <footer className="lh-audio-bar" role="status">
          <button
            type="button"
            className="lh-audio-toggle"
            onClick={() => {
              const a = audioRef.current
              if (!a) return
              if (isPlaying) {
                a.pause()
                setIsPlaying(false)
              } else {
                void a.play().then(() => setIsPlaying(true)).catch(() => {})
              }
            }}
          >
            {isPlaying ? 'Ⅱ 暂停' : '▶ 播放'}
          </button>
          <div className="lh-audio-copy">
            <span>{subtitle}</span>
            <div className="lh-audio-progress">
              <i style={{ width: `${Math.min(100, (elapsed / Math.max(1, duration)) * 100)}%` }} />
            </div>
          </div>
          <span className="lh-audio-time">
            {formatSec(elapsed)} / {formatSec(duration)}
          </span>
          <button type="button" className="lh-audio-mute" onClick={() => setMuted((m) => !m)}>
            {muted ? '🔇' : '🔊'}
          </button>
          <button
            type="button"
            className="lh-audio-mute"
            onClick={() => {
              stopAudio()
              setPlayingClipId(null)
            }}
            aria-label="关闭讲解条"
          >
            ✕
          </button>
        </footer>
      )}
    </div>
  )
}
