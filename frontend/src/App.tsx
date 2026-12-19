import { lazy } from 'react'
import PageBoundary from './components/common/PageBoundary'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { kingdeeTheme } from './styles/theme'
const StaffBoundary = lazy(() => import('./components/common/StaffBoundary'))
const CustomerPortal = lazy(() => import('./pages/customer/CustomerPortal'))
const Portal = lazy(() => import('./pages/portal/Portal'))
const GlobalTour = lazy(() => import('./pages/tour/GlobalTour'))
const LighthouseCenter = lazy(() => import('./pages/lighthouse/LighthouseCenter'))
const Monitoring = lazy(() => import('./pages/portal/Monitoring'))
const Manufacturing = lazy(() => import('./pages/manufacturing/Manufacturing'))
const AppLayout = lazy(() => import('./components/layout/AppLayout'))
const WmsLayout = lazy(() => import('./components/layout/WmsLayout'))
const Dashboard = lazy(() => import('./pages/dashboard/Dashboard'))
const ForecastList = lazy(() => import('./pages/forecast/ForecastList'))
const PurchaseRequestList = lazy(() => import('./pages/purchase/PurchaseRequestList'))
const PurchaseReceiptList = lazy(() => import('./pages/purchase/PurchaseReceiptList'))
const ProductionOrderList = lazy(() => import('./pages/production/ProductionOrderList'))
const MaterialRequisitionList = lazy(() => import('./pages/production/MaterialRequisitionList'))
const OperationPlanList = lazy(() => import('./pages/production/OperationPlanList'))
const OperationReportList = lazy(() => import('./pages/production/OperationReportList'))
const InventoryList = lazy(() => import('./pages/inventory/InventoryList'))
const FinishedGoodsReceiptList = lazy(() => import('./pages/inventory/FinishedGoodsReceiptList'))
const DispatchList = lazy(() => import('./pages/inventory/DispatchList'))
const BomList = lazy(() => import('./pages/bom/BomList'))
const RawMaterialList = lazy(() => import('./pages/materials/RawMaterialList'))
const FinishedMaterialList = lazy(() => import('./pages/materials/FinishedMaterialList'))
const WmsWarehouses = lazy(() => import('./pages/wms/WmsWarehouses'))
const WmsProducts = lazy(() => import('./pages/wms/WmsProducts'))
const WmsInventory = lazy(() => import('./pages/wms/WmsInventory'))
const WmsInbound = lazy(() => import('./pages/wms/WmsInbound'))
const WmsOutbound = lazy(() => import('./pages/wms/WmsOutbound'))
const WmsLogin = lazy(() => import('./pages/wms/WmsLogin'))
const WmsApprovalTasks = lazy(() => import('./pages/wms/WmsApprovalTasks'))
const WmsApprovalChainAdmin = lazy(() => import('./pages/wms/WmsApprovalChainAdmin'))
const WmsStocktake = lazy(() => import('./pages/wms/WmsStocktake'))
const WmsDashboard = lazy(() => import('./pages/wms/WmsDashboard'))
const WmsTransfer = lazy(() => import('./pages/wms/WmsTransfer'))
const WmsObsolete = lazy(() => import('./pages/wms/WmsObsolete'))
const WmsWriteoff = lazy(() => import('./pages/wms/WmsWriteoff'))

export default function App() {
  return (
    <ConfigProvider theme={kingdeeTheme} locale={zhCN}>
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <Routes>
          {/* Portal — no layout */}
          <Route path="/" element={<PageBoundary name="应用中心"><Portal /></PageBoundary>} />
          <Route path="tour" element={<PageBoundary name="全局在线导览"><GlobalTour /></PageBoundary>} />
          <Route path="lighthouse" element={<PageBoundary name="灯塔级透明制造中心"><LighthouseCenter /></PageBoundary>} />
          <Route path="monitoring" element={<PageBoundary name="视频监控"><Monitoring /></PageBoundary>} />
          <Route path="manufacturing" element={<PageBoundary name="制造运营中心"><Manufacturing /></PageBoundary>} />
          <Route path="wms/login" element={<PageBoundary name="登录页面"><WmsLogin /></PageBoundary>} />

          <Route path="customer" element={<PageBoundary name="客户交付空间"><CustomerPortal /></PageBoundary>} />

          {/* ERP system */}
          <Route element={<PageBoundary name="ERP经营管理"><StaffBoundary><AppLayout /></StaffBoundary></PageBoundary>}>
            <Route path="dashboard" element={<PageBoundary name="经营概览"><Dashboard /></PageBoundary>} />
            <Route path="forecast" element={<PageBoundary name="预测订单"><ForecastList /></PageBoundary>} />
            <Route path="purchase/requests" element={<PageBoundary name="采购申请"><PurchaseRequestList /></PageBoundary>} />
            <Route path="purchase/receipts" element={<PageBoundary name="采购入库"><PurchaseReceiptList /></PageBoundary>} />
            <Route path="production/orders" element={<PageBoundary name="生产订单"><ProductionOrderList /></PageBoundary>} />
            <Route path="production/requisitions" element={<PageBoundary name="生产领料"><MaterialRequisitionList /></PageBoundary>} />
            <Route path="production/operation-plans" element={<PageBoundary name="工序计划"><OperationPlanList /></PageBoundary>} />
            <Route path="production/operation-reports" element={<PageBoundary name="工序汇报"><OperationReportList /></PageBoundary>} />
            <Route path="inventory/current" element={<PageBoundary name="库存台账"><InventoryList /></PageBoundary>} />
            <Route path="inventory/finished-receipts" element={<PageBoundary name="成品入库"><FinishedGoodsReceiptList /></PageBoundary>} />
            <Route path="inventory/dispatches" element={<PageBoundary name="发货记录"><DispatchList /></PageBoundary>} />
            <Route path="bom/list" element={<PageBoundary name="产品BOM"><BomList /></PageBoundary>} />
            <Route path="materials/raw" element={<PageBoundary name="原材料"><RawMaterialList /></PageBoundary>} />
            <Route path="materials/finished" element={<PageBoundary name="成品物料"><FinishedMaterialList /></PageBoundary>} />
          </Route>

          {/* WMS system — separate layout, separate DB */}
          <Route element={<PageBoundary name="WMS仓储管理"><WmsLayout /></PageBoundary>}>
            <Route path="wms/dashboard" element={<PageBoundary name="仓储看板"><WmsDashboard /></PageBoundary>} />
            <Route path="wms/inbound" element={<PageBoundary name="扫码入库"><WmsInbound /></PageBoundary>} />
            <Route path="wms/outbound" element={<PageBoundary name="扫码出库"><WmsOutbound /></PageBoundary>} />
            <Route path="wms/transfer" element={<PageBoundary name="调拨单"><WmsTransfer /></PageBoundary>} />
            <Route path="wms/inventory" element={<PageBoundary name="库存查询"><WmsInventory /></PageBoundary>} />
            <Route path="wms/products" element={<PageBoundary name="物料管理"><WmsProducts /></PageBoundary>} />
            <Route path="wms/warehouses" element={<PageBoundary name="仓库管理"><WmsWarehouses /></PageBoundary>} />
            <Route path="wms/approvals" element={<PageBoundary name="待我审批"><WmsApprovalTasks /></PageBoundary>} />
            <Route path="wms/admin/approval-chain" element={<PageBoundary name="审批链配置"><WmsApprovalChainAdmin /></PageBoundary>} />
            <Route path="wms/stocktake" element={<PageBoundary name="库存盘点"><WmsStocktake /></PageBoundary>} />
            <Route path="wms/obsolete" element={<PageBoundary name="呆滞物料"><WmsObsolete /></PageBoundary>} />
            <Route path="wms/writeoff" element={<PageBoundary name="报废与损耗核销"><WmsWriteoff /></PageBoundary>} />
          </Route>

          {/* Unknown URL — bounce back to the portal instead of a blank page */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ConfigProvider>
  )
}
