import { Link } from 'react-router-dom'
import type { MaterialHoldReference } from '../../api/manufacturing'

export default function MaterialHoldBanner({ holds }: { holds?: MaterialHoldReference[] }) {
  if (!holds?.length) return null
  return <div className="mf-material-hold-banner" role="note">
    <strong>涉及未关闭的物料隔离单</strong>
    <p>暂缓新的用料与装入登记。检验、调查和拆出可继续记录。</p>
    {holds.map(hold => <Link key={hold.id} to={`/manufacturing?section=holds&hold=${hold.id}`}>
      隔离单 #{hold.id} / {hold.supplier_lot} / {hold.title}
      <small>{hold.association === 'historical' ? '曾经装配，保留核查' : '当前关联'} / 负责人 {hold.owner}</small>
    </Link>)}
  </div>
}
