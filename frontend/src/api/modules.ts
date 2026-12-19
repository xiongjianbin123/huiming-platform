import client from './client'

const makeApi = (prefix: string) => ({
  list: (params?: Record<string, unknown>) => client.get(`/api/${prefix}/`, { params }),
  get: (id: number) => client.get(`/api/${prefix}/${id}`),
  create: (data: unknown) => client.post(`/api/${prefix}/`, data),
  update: (id: number, data: unknown) => client.put(`/api/${prefix}/${id}`, data),
  remove: (id: number) => client.delete(`/api/${prefix}/${id}`),
  audit: (id: number) => client.post(`/api/${prefix}/${id}/audit`),
  confirm: (id: number) => client.post(`/api/${prefix}/${id}/confirm`),
  issue: (id: number) => client.post(`/api/${prefix}/${id}/issue`),
  bomCheck: (id: number) => client.get(`/api/${prefix}/${id}/bom-check`),
})

export const forecastApi = makeApi('forecasts')
export const purchaseRequestApi = makeApi('purchase-requests')
export const purchaseReceiptApi = makeApi('purchase-receipts')
export const productionOrderApi = makeApi('production-orders')
export const materialRequisitionApi = makeApi('material-requisitions')
export const bomApi = makeApi('bom')
export const inventoryApi = makeApi('inventory')
export const operationPlanApi = makeApi('operation-plans')
export const operationReportApi = makeApi('operation-reports')
export const finishedReceiptApi = makeApi('finished-receipts')
export const dispatchApi = makeApi('dispatches')
export const rawMaterialApi = makeApi('raw-materials')
export const finishedMaterialApi = makeApi('finished-materials')
export const fixedAssetApi = {
  ...makeApi('fixed-assets'),
  stats: () => client.get('/api/fixed-assets/stats'),
  scrap: (id: number) => client.post(`/api/fixed-assets/${id}/scrap`),
  idle: (id: number) => client.post(`/api/fixed-assets/${id}/idle`),
  activate: (id: number) => client.post(`/api/fixed-assets/${id}/activate`),
}

export const dashboardApi = {
  stats: () => client.get('/api/dashboard/stats'),
  flowSummary: () => client.get('/api/dashboard/flow-summary'),
}

export const wmsWarehouseApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/warehouses/', { params }),
  get: (id: number) => client.get(`/api/wms/warehouses/${id}`),
  create: (data: unknown) => client.post('/api/wms/warehouses/', data),
  update: (id: number, data: unknown) => client.put(`/api/wms/warehouses/${id}`, data),
  remove: (id: number) => client.delete(`/api/wms/warehouses/${id}`),
  reorder: (ids: number[]) => client.put('/api/wms/warehouses/reorder', { ids }),
}

export const wmsProductApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/products/', { params }),
  get: (id: number) => client.get(`/api/wms/products/${id}`),
  create: (data: unknown) => client.post('/api/wms/products/', data),
  update: (id: number, data: unknown) => client.put(`/api/wms/products/${id}`, data),
  remove: (id: number) => client.delete(`/api/wms/products/${id}`),
  references: (id: number) => client.get(`/api/wms/products/${id}/references`),
  orders: (id: number) => client.get(`/api/wms/products/${id}/orders`),
  categories: () => client.get('/api/wms/products/categories'),
  downloadTemplate: () => client.get('/api/wms/products/template', { responseType: 'blob' }),
  importExcel: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return client.post('/api/wms/products/import', form, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
}

export const wmsInventoryApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/inventory/', { params }),
  serials: (productId: number, params?: Record<string, unknown>) =>
    client.get(`/api/wms/inventory/${productId}/serials`, { params }),
}

export const wmsSerialApi = {
  scan: (code: string) => client.get(`/api/wms/serials/scan/${encodeURIComponent(code)}`),
  list: (params?: Record<string, unknown>) => client.get('/api/wms/serials/', { params }),
}

export const wmsInboundApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/inbound/', { params }),
  get: (id: number) => client.get(`/api/wms/inbound/${id}`),
  create: (data: unknown) => client.post('/api/wms/inbound/', data),
  suppliers: () => client.get('/api/wms/inbound/suppliers'),
  updateSupplier: (id: number, supplier: string | null) =>
    client.put(`/api/wms/inbound/${id}/supplier`, { supplier }),
  updateRemark: (id: number, remark: string | null) =>
    client.put(`/api/wms/inbound/${id}/remark`, { remark }),
  addItem: (id: number, data: unknown) => client.post(`/api/wms/inbound/${id}/items`, data),
  removeItem: (id: number, itemId: number) => client.delete(`/api/wms/inbound/${id}/items/${itemId}`),
  confirm: (id: number) => client.post(`/api/wms/inbound/${id}/confirm`),
  remove: (id: number) => client.delete(`/api/wms/inbound/${id}`),
}

export const wmsOutboundApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/outbound/', { params }),
  get: (id: number) => client.get(`/api/wms/outbound/${id}`),
  create: (data: unknown) => client.post('/api/wms/outbound/', data),
  customers: () => client.get('/api/wms/outbound/customers'),
  updateCustomer: (id: number, customer: string | null) =>
    client.put(`/api/wms/outbound/${id}/customer`, { customer }),
  updateReason: (id: number, reason: string | null) =>
    client.put(`/api/wms/outbound/${id}/reason`, { reason }),
  updateRemark: (id: number, remark: string | null) =>
    client.put(`/api/wms/outbound/${id}/remark`, { remark }),
  addItem: (id: number, data: unknown) => client.post(`/api/wms/outbound/${id}/items`, data),
  removeItem: (id: number, itemId: number) => client.delete(`/api/wms/outbound/${id}/items/${itemId}`),
  remove: (id: number) => client.delete(`/api/wms/outbound/${id}`),
  submit: (id: number, approverUserIds?: number[]) =>
    client.post(`/api/wms/outbound/${id}/submit`, { approver_user_ids: approverUserIds && approverUserIds.length > 0 ? approverUserIds : undefined }),
  pendingForMe: () => client.get('/api/wms/outbound/pending-for-me'),
  approve: (id: number, comment?: string) => client.post(`/api/wms/outbound/${id}/approve`, { comment }),
  reject: (id: number, comment: string) => client.post(`/api/wms/outbound/${id}/reject`, { comment }),
  resetToDraft: (id: number) => client.post(`/api/wms/outbound/${id}/reset-to-draft`),
  confirmOverride: (id: number, reason: string) => client.post(`/api/wms/outbound/${id}/confirm`, { reason }),
}

export const wmsStocktakeApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/stocktake/', { params }),
  get: (id: number) => client.get(`/api/wms/stocktake/${id}`),
  create: (warehouse_id: number, stocktake_type: string, scope?: { category?: string; product_ids?: number[] }) =>
    client.post('/api/wms/stocktake/', { warehouse_id, stocktake_type, ...scope }),
  updateQuantityLine: (id: number, lineId: number, counted_quantity: number | null, reason?: string) =>
    client.put(`/api/wms/stocktake/${id}/quantity-lines/${lineId}`, { counted_quantity, reason }),
  updateSerialLineReason: (id: number, lineId: number, reason: string | null) =>
    client.put(`/api/wms/stocktake/${id}/serial-lines/${lineId}/reason`, { reason }),
  reviewQuantityLine: (id: number, lineId: number) =>
    client.post(`/api/wms/stocktake/${id}/quantity-lines/${lineId}/review`),
  reviewSerialLine: (id: number, lineId: number) =>
    client.post(`/api/wms/stocktake/${id}/serial-lines/${lineId}/review`),
  scan: (id: number, serial_no: string) => client.post(`/api/wms/stocktake/${id}/scan`, { serial_no }),
  submit: (id: number) => client.post(`/api/wms/stocktake/${id}/submit`),
  confirm: (id: number) => client.post(`/api/wms/stocktake/${id}/confirm`),
  cancel: (id: number) => client.post(`/api/wms/stocktake/${id}/cancel`),
}

export const wmsTransferApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/transfer/', { params }),
  get: (id: number) => client.get(`/api/wms/transfer/${id}`),
  create: (from_warehouse_id: number, to_warehouse_id: number) =>
    client.post('/api/wms/transfer/', { from_warehouse_id, to_warehouse_id }),
  addItem: (id: number, data: unknown) => client.post(`/api/wms/transfer/${id}/items`, data),
  removeItem: (id: number, itemId: number) => client.delete(`/api/wms/transfer/${id}/items/${itemId}`),
  submit: (id: number) => client.post(`/api/wms/transfer/${id}/submit`),
  confirm: (id: number) => client.post(`/api/wms/transfer/${id}/confirm`),
  cancel: (id: number) => client.post(`/api/wms/transfer/${id}/cancel`),
}

export const wmsObsoleteApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/obsolete/', { params }),
}

export const wmsWriteoffApi = {
  list: (params?: Record<string, unknown>) => client.get('/api/wms/writeoff/', { params }),
  get: (id: number) => client.get(`/api/wms/writeoff/${id}`),
  create: (warehouse_id: number, writeoff_type: string) =>
    client.post('/api/wms/writeoff/', { warehouse_id, writeoff_type }),
  addItem: (id: number, data: unknown) => client.post(`/api/wms/writeoff/${id}/items`, data),
  removeItem: (id: number, itemId: number) => client.delete(`/api/wms/writeoff/${id}/items/${itemId}`),
  submit: (id: number) => client.post(`/api/wms/writeoff/${id}/submit`),
  confirm: (id: number) => client.post(`/api/wms/writeoff/${id}/confirm`),
  reject: (id: number, comment: string) => client.post(`/api/wms/writeoff/${id}/reject`, { comment }),
  cancel: (id: number) => client.post(`/api/wms/writeoff/${id}/cancel`),
}

export const wmsDashboardApi = {
  overview: () => client.get('/api/wms/dashboard/overview'),
  monthly: (months = 6) => client.get('/api/wms/dashboard/monthly', { params: { months } }),
}
