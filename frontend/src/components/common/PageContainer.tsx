import { Breadcrumb, Typography } from 'antd'

interface Props {
  title: string
  breadcrumb?: string[]
  children: React.ReactNode
  extra?: React.ReactNode
}

export default function PageContainer({ title, breadcrumb = [], children, extra }: Props) {
  return (
    <div>
      <div className="hm-page-header">
        <div>
          {breadcrumb.length > 0 && (
            <Breadcrumb
              items={breadcrumb.map((b) => ({ title: b }))}
            />
          )}
          <Typography.Title level={4}>{title}</Typography.Title>
        </div>
        {extra}
      </div>
      {children}
    </div>
  )
}
