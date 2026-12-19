import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { FactoryProduct } from '../../api/manufacturing'
import './ProductCatalogWorkbench.css'
import ProductActivity from './ProductActivity'

function ProductProfile({ product: p, factory }: {product: FactoryProduct; factory: string}) {
  const [photo,setPhoto]=useState(0)
  const gallery=p.gallery?.length?p.gallery:[p.image]
  return <article className="mpc-profile">
    <Link className="mf-text" to="/manufacturing?section=products">← 全部产品档案</Link>
    <div className="mpc-hero"><div><img src={'/products/'+gallery[photo]} alt={p.official_name||p.name} />{gallery.length>1&&<div className="mpc-thumbnails">{gallery.map((image,i)=><button key={image} aria-label={`产品图片 ${i+1}`} aria-pressed={photo===i} onClick={()=>setPhoto(i)}><img src={'/products/'+image} alt="" /></button>)}</div>}</div><section><span>{p.family}系列{p.image_kind==='solution'?' · 架构方案':''}</span><h2>{p.official_name||p.name}</h2><p className="mpc-model">{p.model||'型号待补充'}</p><p>{p.intro||p.description}</p><div className="mpc-tags">{p.tags?.map(t=><span key={t}>{t}</span>)}</div><nav aria-label="产品业务入口"><Link to={'/manufacturing?section=routes&product='+encodeURIComponent(p.id)}>工艺版本</Link><Link to={'/manufacturing?section=search&kind=unit&q='+encodeURIComponent(p.id)}>单件过程档案</Link><a href={`${factory}?view=products&product=${encodeURIComponent(p.id)}`} target="_blank" rel="noopener noreferrer">三维产品展厅 ↗</a></nav></section></div>
    <ProductActivity productId={p.id} />
    {!!p.features?.length&&<section className="mpc-features"><h3>功能特点</h3><div>{p.features.map(f=><span key={f}>{f}</span>)}</div></section>}
    {p.tables?.map((table,i)=><details className="mpc-table" key={i}><summary>{table.title}</summary><div><table><tbody>{table.rows.map((row,j)=><tr key={j}>{row.map((cell,k)=><td key={k} colSpan={cell.colSpan} rowSpan={cell.rowSpan}>{cell.text}</td>)}</tr>)}</tbody></table></div></details>)}
    {p.diagrams?.map(image=><details className="mpc-diagram" key={image}><summary>组网与应用示意</summary><img loading="lazy" src={'/products/'+image} alt={`${p.official_name||p.name}组网示意`} /></details>)}
  </article>
}

export default function ProductCatalogWorkbench({ products, factory, query }: {products: FactoryProduct[]; factory: string; query: string}) {
  const [params]=useSearchParams(), selected=params.get('product')
  const [family,setFamily]=useState('')
  const families=[...new Set(products.map(p=>p.family))], product=products.find(p=>p.id===selected)
  const tokens=query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean)
  const filtered=products.filter(p=>(!family||p.family===family)&&tokens.every(t=>[p.id,p.name,p.official_name,p.model,p.family].join(' ').toLocaleLowerCase().includes(t)))
  if(selected)return product?<ProductProfile key={product.id} product={product} factory={factory}/>:<div role="alert" className="mpc-empty">没有找到该产品。<Link to="/manufacturing?section=products">返回产品目录</Link></div>
  return <section className="mpc-catalog" aria-label="玄系列产品档案"><header><div><h2>玄系列硬件目录</h2><p>{products.length} 项产品 · {families.length} 个系列</p></div><span aria-live="polite">当前 {filtered.length} 项</span></header><nav className="mpc-families" aria-label="产品系列筛选"><button aria-pressed={!family} onClick={()=>setFamily('')}>全部</button>{families.map(f=><button key={f} aria-pressed={family===f} onClick={()=>setFamily(f)}>{f}<small>{products.filter(p=>p.family===f).length}</small></button>)}</nav><div className="mpc-grid">{filtered.map(p=><Link className="mpc-card" key={p.id} to={'/manufacturing?section=products&product='+encodeURIComponent(p.id)}><img loading="lazy" src={'/products/'+p.image} alt=""/><div><span>{p.family}系列</span><h3>{p.official_name||p.name}</h3><p>{p.model||'型号待补充'}</p><small>查看产品档案 ↗</small></div></Link>)}</div>{!filtered.length&&<p className="mpc-empty">没有匹配产品，请调整搜索词或系列。</p>}</section>
}
