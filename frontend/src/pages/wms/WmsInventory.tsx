import type {ColumnType} from 'antd/es/table'
import { useState, useEffect, useRef, useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Card, Table, Tag, Input, Select, Space, Button, Typography, Spin, Drawer, Switch, Alert } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { wmsInventoryApi, wmsWarehouseApi } from '../../api/modules'
import ProductOrdersPanel from '../../components/wms/ProductOrdersPanel'
import InventoryReconciliation from '../inventory/InventoryReconciliation'

const COLUMN_ORDER_KEY = 'wms_inventory_column_order'
const COLUMN_WIDTH_KEY = 'wms_inventory_column_width'
const DEFAULT_COLUMN_ORDER = ['barcode', 'sku', 'name', 'warehouse', 'quantity', 'min_stock', 'max_stock', 'updatedAt']
const DEFAULT_WIDTHS: Record<string, number> = {
  barcode: 140, sku: 110, name: 200, warehouse: 130, quantity: 100, min_stock: 80, max_stock: 80, updatedAt: 100,
}

function ResizableHeaderCell(props: React.ThHTMLAttributes<HTMLTableCellElement> & {columnKey?:string;onDragStartCol?:(key:string)=>void;onDropCol?:(key:string)=>void;onResizeStart?:(event:React.MouseEvent,key:string)=>void}) {
  const { columnKey, onDragStartCol, onDropCol, onResizeStart, children, style, ...restProps } = props
  if (!columnKey) return <th {...restProps} style={style}>{children}</th>
  return (
    <th
      {...restProps}
      draggable
      onDragStart={() => onDragStartCol?.(columnKey)}
      onDragOver={(e: React.DragEvent) => e.preventDefault()}
      onDrop={(e: React.DragEvent) => { e.preventDefault(); onDropCol?.(columnKey) }}
      style={{ ...style, position: 'relative', cursor: 'move', userSelect: 'none' }}
    >
      {children}
      <span
        draggable={false}
        onMouseDown={(e: React.MouseEvent) => onResizeStart?.(e, columnKey)}
        onClick={(e: React.MouseEvent) => e.stopPropagation()}
        className="col-resize-handle"
        style={{
          position: 'absolute', right: -4, top: 0, bottom: 0, width: 8,
          cursor: 'col-resize', zIndex: 10, display: 'flex', justifyContent: 'center',
        }}
      >
        <span style={{ width: 1, height: '60%', margin: 'auto 0', background: '#d9d9d9' }} />
      </span>
    </th>
  )
}

const { Title } = Typography
const { Option } = Select

interface Product { id: number; barcode?: string; sku: string; name: string; unit: string; min_stock: number; max_stock?: number | null; enable_serial: boolean }
interface Warehouse { id: number; name: string }
interface InventoryItem { bridge?:{mapping_id:number;available:number;frozen:number}|null; id: number; quantity: number; updatedAt: string; alert?: 'low' | 'high' | null; product: Product; warehouse: Warehouse }
interface SerialNumber { id: number; serialNo: string; status: string; warehouse?: { id: number; name: string }; updatedAt: string }

const STATUS_COLOR: Record<string, string> = { in_stock: 'success', out_stock: 'default' }
const STATUS_LABEL: Record<string, string> = { in_stock: '在库', out_stock: '已出库' }

const formatDate = (v: string) => {
  const d = new Date(v)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export default function WmsInventory() {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeOnly=searchParams.get('active_only')==='true'
  const initialWarehouseId = searchParams.get('warehouse_id')
  const [data, setData] = useState<InventoryItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [readError,setReadError]=useState(false)
  const latestRead=useRef(0)
  const [search, setSearch] = useState(searchParams.get('search') || '')
  const [warehouseId, setWarehouseId] = useState<number | undefined>(initialWarehouseId ? Number(initialWarehouseId) : undefined)
  const [alertOnly, setAlertOnly] = useState(searchParams.get('alert_only') === 'true')
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [serialsMap, setSerialsMap] = useState<Record<number, SerialNumber[]>>({})
  const [serialsLoading, setSerialsLoading] = useState<Record<number, boolean>>({})
  const [columnOrder, setColumnOrder] = useState<string[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(COLUMN_ORDER_KEY) || 'null')
      if (Array.isArray(saved) && DEFAULT_COLUMN_ORDER.every(k => saved.includes(k))) return saved
    } catch { /* ignore */ }
    return DEFAULT_COLUMN_ORDER
  })
  const [columnWidths, setColumnWidths] = useState<Record<string, number>>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(COLUMN_WIDTH_KEY) || 'null')
      if (saved && typeof saved === 'object') return saved
    } catch { /* ignore */ }
    return {}
  })
  const dragKeyRef = useRef<string | null>(null)
  const resizingRef = useRef<{ key: string; startX: number } | null>(null)
  const [ordersProduct, setOrdersProduct] = useState<Product | null>(null)

  useEffect(() => {
    localStorage.setItem(COLUMN_ORDER_KEY, JSON.stringify(columnOrder))
  }, [columnOrder])
  useEffect(() => {
    localStorage.setItem(COLUMN_WIDTH_KEY, JSON.stringify(columnWidths))
  }, [columnWidths])

  const handleDragStartCol = useCallback((key: string) => { dragKeyRef.current = key }, [])
  const handleDropCol = useCallback((key: string) => {
    const from = dragKeyRef.current
    dragKeyRef.current = null
    if (!from || from === key) return
    setColumnOrder(prev => {
      if (!prev.includes(from) || !prev.includes(key)) return prev
      const next = [...prev]
      const fromIdx = next.indexOf(from)
      const toIdx = next.indexOf(key)
      next.splice(fromIdx, 1)
      next.splice(toIdx, 0, from)
      return next
    })
  }, [])
  const handleResizeStart = useCallback((e: React.MouseEvent, key: string) => {
    e.stopPropagation()
    e.preventDefault()
    resizingRef.current = { key, startX: e.clientX }
    const onMove = (ev: MouseEvent) => {
      if (!resizingRef.current) return
      const delta = ev.clientX - resizingRef.current.startX
      resizingRef.current.startX = ev.clientX
      const activeKey = resizingRef.current.key
      setColumnWidths(prev => {
        const current = prev[activeKey] ?? DEFAULT_WIDTHS[activeKey] ?? 100
        return { ...prev, [activeKey]: Math.max(60, current + delta) }
      })
    }
    const onUp = () => {
      resizingRef.current = null
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
    }
    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
  }, [])

  const fetchData = useCallback(async (p:number) => {
    const token=++latestRead.current
    setLoading(true);setReadError(false);setData([]);setTotal(0)
    try {
      const res = await wmsInventoryApi.list({ page: p, page_size: 20, search: search || undefined, warehouse_id: warehouseId, alert_only: alertOnly || undefined, active_only:activeOnly || undefined })
      if(token!==latestRead.current)return
      setData(res.data.items)
      setTotal(res.data.total)
      setSerialsMap({})
    } catch {if(token===latestRead.current)setReadError(true)} finally {
      if(token===latestRead.current)setLoading(false)
    }
  },[search,warehouseId,alertOnly,activeOnly])

  useEffect(() => {
    wmsWarehouseApi.list().then(r => setWarehouses(r.data))
  }, [])

  useEffect(() => { const request=latestRead; setPage(1); void fetchData(1); return()=>{request.current++} }, [fetchData])

  const loadSerials = async (productId: number) => {
    if (serialsMap[productId]) return
    setSerialsLoading(prev => ({ ...prev, [productId]: true }))
    try {
      const res = await wmsInventoryApi.serials(productId, { limit: 100 })
      setSerialsMap(prev => ({ ...prev, [productId]: res.data }))
    } finally {
      setSerialsLoading(prev => { const n = { ...prev }; delete n[productId]; return n })
    }
  }

  const onExpand = (expanded: boolean, row: InventoryItem) => {
    if (expanded && row.product.enable_serial) loadSerials(row.product.id)
  }

  const serialColumns = [
    { title: '序列号', dataIndex: 'serialNo', width: 200, ellipsis: true },
    {
      title: '状态', dataIndex: 'status', width: 80, align: 'center' as const,
      render: (v: string) => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v] || v}</Tag>,
    },
    { title: '所在仓库', width: 120, ellipsis: true, render: (_: unknown, s: SerialNumber) => s.warehouse?.name || '—' },
    { title: '最后更新', dataIndex: 'updatedAt', width: 120, align: 'right' as const, render: formatDate },
  ]

  const columnDefs: Record<string, ColumnType<InventoryItem>> = {
    barcode: {
      key: 'barcode', title: '条形码', dataIndex: ['product', 'barcode'], width: 140, ellipsis: true,
      render: (v: string) => v || <span style={{ color: '#ccc' }}>—</span>,
    },
    sku: { key: 'sku', title: '型号规格', dataIndex: ['product', 'sku'], width: 110, ellipsis: true },
    name: {
      key: 'name', title: '物料名称', dataIndex: ['product', 'name'], width: 200, ellipsis: true,
      render: (v: string, r: InventoryItem) => (
        <Space size={4}>
          <Button type="link" size="small" style={{ padding: 0, height: 'auto' }} onClick={() => setOrdersProduct(r.product)}>{v}</Button>
          {r.product.enable_serial && <Tag color="blue" style={{ marginRight: 0, fontSize: 12 }}>序列号</Tag>}
        </Space>
      ),
    },
    warehouse: { key: 'warehouse', title: '仓库', dataIndex: ['warehouse', 'name'], width: 130, ellipsis: true },
    quantity: {
      key: 'quantity', title: '库存数量', width: 100, align: 'right' as const,
      render: (_: unknown, r: InventoryItem) => (
        <div><Tag color={r.alert === 'low' ? 'red' : r.alert === 'high' ? 'orange' : 'green'} style={{ marginRight: 0 }}>
          {r.quantity} {r.product.unit}
        </Tag>{r.bridge&&<small style={{display:"block",marginTop:5,color:"#58725f"}}>联动回执：可用 {r.bridge.available} / 冻结 {r.bridge.frozen}</small>}</div>
      ),
    },
    min_stock: { key: 'min_stock', title: '最低库存', dataIndex: ['product', 'min_stock'], width: 80, align: 'right' as const },
    max_stock: {
      key: 'max_stock', title: '最高库存', dataIndex: ['product', 'max_stock'], width: 80, align: 'right' as const,
      render: (v: number | null) => v ?? <span style={{ color: '#ccc' }}>—</span>,
    },
    updatedAt: { key: 'updatedAt', title: '更新时间', dataIndex: 'updatedAt', width: 100, align: 'right' as const, render: formatDate },
  }
  const columns = columnOrder.map(k => ({
    ...columnDefs[k],
    width: columnWidths[k] ?? columnDefs[k].width,
    onHeaderCell: () => ({
      style: {width: columnWidths[k] ?? columnDefs[k].width},
      columnKey: k,
      onDragStartCol: handleDragStartCol,
      onDropCol: handleDropCol,
      onResizeStart: handleResizeStart,
    }),
  }))

  return (
    <div style={{ padding: '20px 16px', minWidth:0 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>库存查询</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 库存查询</div>
      </div>

      <InventoryReconciliation />
      {activeOnly&&<p style={{fontSize:13,color:'#215e49'}}>当前仅查看启用仓库，与看板预警范围一致。 <Button type="link" onClick={()=>setSearchParams(previous=>{const next=new URLSearchParams(previous);next.delete('active_only');return next})}>查看全部仓库</Button></p>}
      <Card size="small">
        <div className="hm-inventory-toolbar" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap:'wrap', gap:12 }}>
          <Space wrap style={{maxWidth:'100%'}}>
            <Input.Search placeholder="物料名/条形码/型号规格" style={{ width:260,maxWidth:'100%' }} allowClear defaultValue={search}
              onSearch={v => setSearch(v)} onChange={e => !e.target.value && setSearch('')} />
            <Select placeholder="全部仓库" style={{ width: 140 }} allowClear value={warehouseId} onChange={v => {
              setWarehouseId(v)
              setSearchParams(previous=>{const next=new URLSearchParams(previous);if(v)next.set('warehouse_id',String(v));else next.delete('warehouse_id');return next})
            }}>
              {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
            </Select>
            <Space size={6}>
              <Switch size="small" checked={alertOnly} onChange={v=>{setAlertOnly(v);setSearchParams(previous=>{const next=new URLSearchParams(previous);if(v)next.set('alert_only','true');else next.delete('alert_only');return next})}} />
              <span style={{ fontSize: 12, color: '#666' }}>只看预警</span>
            </Space>
          </Space>
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => fetchData(page)}>刷新</Button>
          </Space>
        </div>

        {readError&&<Alert type="error" title="当前库存范围暂时无法读取，请刷新后重试。" style={{marginBottom:12}}/>}
        <Table
          dataSource={data}
          locale={{emptyText:<span style={{color:'#607365'}}>{readError?'库存数据待重新读取':alertOnly?'当前范围没有触发预警的库存记录':'当前范围暂无库存记录'}</span>}}
          columns={columns}
          rowKey="id"
          loading={loading}
          size="small"
          scroll={{ x: 1000 }}
          tableLayout="fixed"
          components={{ header: { cell: ResizableHeaderCell } }}
          expandable={{
            onExpand,
            expandedRowRender: (row: InventoryItem) => {
              if (!row.product.enable_serial) {
                return <div style={{ padding: '8px 48px', color: '#999' }}>该产品未启用序列号管理</div>
              }
              if (serialsLoading[row.product.id]) {
                return <div style={{ padding: '8px 48px' }}><Spin size="small" /> 加载中...</div>
              }
              const serials = serialsMap[row.product.id]
              if (!serials) return <div style={{ padding: '8px 48px', color: '#999' }}>点击展开行加载序列号</div>
              if (serials.length === 0) return <div style={{ padding: '8px 48px', color: '#999' }}>暂无序列号记录</div>
              return (
                <div style={{ padding: '8px 48px' }}>
                  <Table dataSource={serials} columns={serialColumns} rowKey="id" size="small" pagination={false} />
                </div>
              )
            },
          }}
          rowClassName={(row: InventoryItem) => row.alert === 'low' ? 'low-stock-row' : row.alert === 'high' ? 'high-stock-row' : ''}
          pagination={{ current: page, pageSize: 20, total, showTotal: t => `共 ${t} 条`, onChange: p => { setPage(p); fetchData(p) } }}
        />
      </Card>

      <Drawer
        title={ordersProduct ? `${ordersProduct.name}（${ordersProduct.sku}）相关出入库单` : ''}
        open={!!ordersProduct} onClose={() => setOrdersProduct(null)} width={800}
      >
        {ordersProduct && <ProductOrdersPanel productId={ordersProduct.id} />}
      </Drawer>

      <style>{`
        .hm-inventory-toolbar > .ant-space > .ant-space-item { max-width:100%; }
        .low-stock-row td { background-color: #fff5f5 !important; }
        .high-stock-row td { background-color: #fff8e6 !important; }
        .col-resize-handle:hover > span { background: #1677ff !important; width: 2px !important; }
      `}</style>
    </div>
  )
}
