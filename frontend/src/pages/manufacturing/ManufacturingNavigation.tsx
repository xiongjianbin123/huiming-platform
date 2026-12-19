import { useState } from 'react'
import type { ReactNode, Ref } from 'react'
import { navigationGroups, matchNavigation } from './navigationGroups'
import './ManufacturingNavigation.css'

export default function ManufacturingNavigation({ sections, current, onSelect, issueCount, navigationRef }: { sections: {id:string;label:string;icon:ReactNode}[]; current:string; onSelect:(id:string)=>void; issueCount:number; navigationRef:Ref<HTMLElement> }) {
  const [query,setQuery]=useState('')
  const [mobileOpen,setMobileOpen]=useState(false)
  const [expanded,setExpanded]=useState<string[]>(navigationGroups.filter(g=>g.id==='work'||g.sections.includes(current)).map(g=>g.id))
  const [previousCurrent,setPreviousCurrent]=useState(current)
  if(previousCurrent!==current){
    setPreviousCurrent(current)
    // Deep links reveal their group without resetting other groups or the scroll container.
    const group=navigationGroups.find(g=>g.sections.includes(current))
    if(group&&!expanded.includes(group.id))setExpanded([...expanded,group.id])
  }
  const matches=sections.filter(s=>navigationGroups.some(g=>g.sections.includes(s.id)&&matchNavigation(s.label,s.id,g.title,query)))
  const currentLabel=sections.find(s=>s.id===current)?.label||'工厂总览'
  return <nav ref={navigationRef} className="mf-group-navigation" aria-label="制造运营导航" data-mobile-open={mobileOpen}>
    <button className="mf-navigation-toggle" aria-expanded={mobileOpen} aria-controls="manufacturing-navigation-content" onClick={()=>setMobileOpen(v=>!v)}><span>{currentLabel}</span><span>{mobileOpen?'收起功能':'浏览全部功能'} {mobileOpen?'−':'＋'}</span></button>
    <div id="manufacturing-navigation-content" className="mf-nav-content"><label className="mf-nav-search"><span>查找功能</span><input aria-label="查找制造功能" placeholder="搜索设备、检验、工序…" value={query} onChange={e=>setQuery(e.target.value)} /></label>
    {query&&<div className="mf-nav-search-count"><span>{matches.length} 项匹配</span><button onClick={()=>setQuery('')}>清除</button></div>}
    {navigationGroups.map(group=>{
      const items=matches.filter(s=>group.sections.includes(s.id))
      if(!items.length)return null
      const open=!!query||expanded.includes(group.id)
      const active=group.sections.includes(current)
      return <section key={group.id} className={active?'has-current':''}><button className="mf-nav-group-toggle" aria-expanded={open} aria-controls={`nav-group-${group.id}`} onClick={()=>setExpanded(old=>old.includes(group.id)?old.filter(id=>id!==group.id):[...old,group.id])} disabled={!!query}><span>{group.title}</span><small>{items.length} {open?'−':'＋'}</small></button><div id={`nav-group-${group.id}`} hidden={!open}>{items.map(s=><button key={s.id} aria-label={s.label} title={s.label} aria-current={current===s.id?'page':undefined} className={current===s.id?'selected':''} onClick={()=>onSelect(s.id)}>{s.icon}<span>{s.label}</span>{s.id==='issues'&&issueCount>0&&<b>{issueCount}</b>}</button>)}</div></section>
    })}
    {!matches.length&&<p className="mf-nav-no-results">没有匹配功能，试试“设备”或“检验”。</p>}
    </div>
  </nav>
}
