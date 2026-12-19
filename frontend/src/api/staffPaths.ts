const apiRoots = ['/api/shipments', '/api/stock-bridge', '/api/order-links', '/api/wms/', '/api/manufacturing/', '/api/forecasts', '/api/purchase-requests', '/api/purchase-receipts', '/api/production-orders', '/api/material-requisitions', '/api/bom', '/api/inventory', '/api/operation-plans', '/api/operation-reports', '/api/finished-receipts', '/api/dispatches', '/api/dashboard', '/api/raw-materials', '/api/finished-materials', '/api/fixed-assets']
export const isStaffApi = (url: string) => apiRoots.some(root => root.endsWith('/') ? url.startsWith(root) : url === root || url.startsWith(root + '/') || url.startsWith(root + '?'))
const pageRoots = ['/manufacturing', '/dashboard', '/forecast', '/purchase/requests', '/purchase/receipts', '/production/orders', '/production/requisitions', '/production/operation-plans', '/production/operation-reports', '/inventory/current', '/inventory/finished-receipts', '/inventory/dispatches', '/bom/list', '/materials/raw', '/materials/finished']
export function staffReturn(value: string | null): string {
  if (!value || value.includes('\\') || value.startsWith('//')) return '/wms/outbound'
  const path = value.split(/[?#]/)[0]
  return pageRoots.includes(path) || path.startsWith('/wms/') && path !== '/wms/login' ? value : '/wms/outbound'
}
