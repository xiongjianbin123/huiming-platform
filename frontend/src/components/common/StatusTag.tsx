import { Tag } from 'antd'
import { STATUS_COLORS } from '../../styles/theme'

interface Props {
  status?: string | null
}

export default function StatusTag({ status }: Props) {
  if (!status) return <Tag className="hm-status-tag hm-status-tag--empty">-</Tag>
  return (
    <Tag color={STATUS_COLORS[status] ?? 'default'} className="hm-status-tag">
      <span className="hm-status-dot" aria-hidden="true" />
      {status}
    </Tag>
  )
}
