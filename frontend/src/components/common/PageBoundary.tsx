import BrandLogo from './BrandLogo'
import { Component, Suspense } from 'react'
import type { ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import './PageBoundary.css'

class PageFailure extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() { return { failed: true } }

  render() {
    if (!this.state.failed) return this.props.children
    return <section className="hm-page-state" role="alert">
      <BrandLogo />
      <h2>页面暂时无法加载</h2>
      <p>请重新加载本页，或返回应用中心后重试。</p>
      <div className="hm-page-state-actions">
        <button onClick={() => window.location.reload()}>重新加载页面</button>
        <a href="/">返回应用中心</a>
      </div>
    </section>
  }
}

export default function PageBoundary({ name, children }: { name: string; children: ReactNode }) {
  const location = useLocation()
  return <PageFailure key={location.pathname}>
    <Suspense fallback={<section className="hm-page-state" role="status" aria-live="polite">
      <BrandLogo />
      <h2>正在打开{name}</h2>
      <p>页面准备好后会自动显示。</p>
      <div className="hm-page-state-placeholder" aria-hidden="true"><i /><i /><i /></div>
    </section>}>{children}</Suspense>
  </PageFailure>
}
