import './OrderDirectory.css'

export default function OrderDirectoryPager({offset, total, count, hasMore, busy, onPage}: {
  offset: number; total: number; count: number; hasMore: boolean; busy: boolean; onPage: (offset: number) => void
}) {
  return <nav className="od-pagination" aria-label="ERP订单分页">
    <button type="button" disabled={busy || offset <= 0} onClick={() => onPage(Math.max(0, offset - 25))}>上一页订单</button>
    <span>{count ? offset + 1 : 0}–{count ? offset + count : 0} / {total}</span>
    <button type="button" disabled={busy || !hasMore} onClick={() => onPage(offset + 25)}>下一页订单</button>
  </nav>
}
