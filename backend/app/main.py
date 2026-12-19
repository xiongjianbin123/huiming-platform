import os
from fastapi import APIRouter, FastAPI, Depends
from app.deps_wms_auth import get_current_wms_user
from app.private_cache import PrivateApiCache
from fastapi.middleware.cors import CORSMiddleware

from app.database import engine, Base
from app.database_wms import wms_engine, WmsBase, WmsSessionLocal
from app.db_migrate_wms import ensure_wms_schema
from app.security import hash_password
import app.models  # ensure all models are registered (includes WMS models → WmsBase)
from app.models.wms import WmsUser
from app.routers import manufacturing
from app.routers import order_links,stock_bridge,order_control,shipments
from app.routers import manufacturing_products
from app.routers import manufacturing_delivery
from app.routers import manufacturing_spares
from app.routers import manufacturing_environment
from app.routers import manufacturing_customers, customer_portal
from app.routers import manufacturing_signals
from app.routers import manufacturing_tooling
from app.routers import manufacturing_care
from app.routers import manufacturing_trace
from app.routers import manufacturing_genealogy
from app.routers import manufacturing_quarantine
from app.routers import manufacturing_engineering
from app.routers import manufacturing_routes
from app.routers import manufacturing_recovery
from app.routers import manufacturing_lab
from app.routers import manufacturing_rework
from app.routers import manufacturing_first_article
from app.routers import manufacturing_release
from app.routers import manufacturing_search
from app.routers import manufacturing_quality
from app.routers import manufacturing_tasks
from app.routers import manufacturing_energy
from app.routers import manufacturing_timeline
from app.routers import manufacturing_interop
from app.routers import tour_tts
from app.routers import (
    forecast, purchase_request, purchase_receipt,
    production_order, material_requisition, bom,
    inventory, operation_plan, operation_report,
    finished_goods_receipt, dispatch, dashboard,
    raw_material, finished_material, fixed_asset,
)
from app.routers import (
    wms_warehouses, wms_products, wms_inventory, wms_serials, wms_inbound, wms_outbound,
    wms_auth, wms_approval_chain, wms_stocktake, wms_dashboard, wms_transfer, wms_obsolete, wms_writeoff,
)

Base.metadata.create_all(bind=engine)
WmsBase.metadata.create_all(bind=wms_engine)
ensure_wms_schema(wms_engine)
stock_bridge.m.install_guards(wms_engine)


def _seed_default_wms_admin():
    init_user = os.environ.get("HM_INIT_ADMIN_USER", "").strip()
    init_pass = os.environ.get("HM_INIT_ADMIN_PASSWORD", "").strip()
    if not init_user or not init_pass:
        return
    db = WmsSessionLocal()
    try:
        if db.query(WmsUser).count() == 0:
            db.add(WmsUser(
                username=init_user,
                password_hash=hash_password(init_pass),
                display_name="管理员",
                is_admin=True,
            ))
            db.commit()
            print(f"[WMS] 已初始化管理员账号 {init_user}")
    finally:
        db.close()


_seed_default_wms_admin()

app = FastAPI(title="金蝶ERP系统", version="1.0.0", docs_url="/docs")
app.add_middleware(PrivateApiCache)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(stock_bridge.router,prefix="/api/stock-bridge",tags=["双账库存联动"])

app.include_router(order_links.router,prefix="/api/order-links",tags=["订单全过程关联"])
app.include_router(order_control.router,prefix="/api/production-orders",tags=["订单交付核查"])
app.include_router(shipments.router,prefix="/api/shipments",tags=["装箱与逐件交付"])

app.include_router(forecast.router, prefix="/api/forecasts", tags=["预测单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(purchase_request.router, prefix="/api/purchase-requests", tags=["采购申请单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(purchase_receipt.router, prefix="/api/purchase-receipts", tags=["采购入库单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(production_order.router, prefix="/api/production-orders", tags=["生产订单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(material_requisition.router, prefix="/api/material-requisitions", tags=["生产领料单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(bom.router, prefix="/api/bom", tags=["物料清单BOM"], dependencies=[Depends(get_current_wms_user)])
app.include_router(inventory.router, prefix="/api/inventory", tags=["即时库存"], dependencies=[Depends(get_current_wms_user)])
app.include_router(operation_plan.router, prefix="/api/operation-plans", tags=["工序计划"], dependencies=[Depends(get_current_wms_user)])
app.include_router(operation_report.router, prefix="/api/operation-reports", tags=["工序汇报"], dependencies=[Depends(get_current_wms_user)])
app.include_router(finished_goods_receipt.router, prefix="/api/finished-receipts", tags=["成品入库单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(dispatch.router, prefix="/api/dispatches", tags=["出库单"], dependencies=[Depends(get_current_wms_user)])
app.include_router(dashboard.router, prefix="/api/dashboard", tags=["仪表盘"], dependencies=[Depends(get_current_wms_user)])
app.include_router(raw_material.router, prefix="/api/raw-materials", tags=["原料"], dependencies=[Depends(get_current_wms_user)])
app.include_router(finished_material.router, prefix="/api/finished-materials", tags=["成品"], dependencies=[Depends(get_current_wms_user)])
app.include_router(fixed_asset.router, prefix="/api/fixed-assets", tags=["固定资产"], dependencies=[Depends(get_current_wms_user)])


wms_business = APIRouter(dependencies=[Depends(get_current_wms_user)])

wms_business.include_router(wms_warehouses.router, prefix="/api/wms/warehouses", tags=["WMS-仓库"])
wms_business.include_router(wms_products.router, prefix="/api/wms/products", tags=["WMS-商品"])
wms_business.include_router(wms_inventory.router, prefix="/api/wms/inventory", tags=["WMS-库存"])
wms_business.include_router(wms_serials.router, prefix="/api/wms/serials", tags=["WMS-序列号"])
wms_business.include_router(wms_inbound.router, prefix="/api/wms/inbound", tags=["WMS-入库"])
wms_business.include_router(wms_outbound.router, prefix="/api/wms/outbound", tags=["WMS-出库"])
app.include_router(wms_auth.router, prefix="/api/wms/auth", tags=["WMS-认证"])
wms_business.include_router(wms_approval_chain.router, prefix="/api/wms/approval-chain", tags=["WMS-审批链"])
wms_business.include_router(wms_stocktake.router, prefix="/api/wms/stocktake", tags=["WMS-盘点"])
wms_business.include_router(wms_dashboard.router, prefix="/api/wms/dashboard", tags=["WMS-看板"])
wms_business.include_router(wms_transfer.router, prefix="/api/wms/transfer", tags=["WMS-调拨"])
wms_business.include_router(wms_obsolete.router, prefix="/api/wms/obsolete", tags=["WMS-呆滞"])
wms_business.include_router(wms_writeoff.router, prefix="/api/wms/writeoff", tags=["WMS-报废损耗"])


app.include_router(wms_business)
app.include_router(manufacturing.router, prefix="/api/manufacturing", tags=["制造运营"])
app.include_router(manufacturing_delivery.router, prefix="/api/manufacturing", tags=["交付资料准备"])
app.include_router(manufacturing_signals.router, prefix="/api/manufacturing", tags=["设备状态依据"])
app.include_router(manufacturing_tooling.router, prefix="/api/manufacturing", tags=["治具工装"])
app.include_router(manufacturing_care.router, prefix="/api/manufacturing", tags=["设备维护"])
app.include_router(manufacturing_trace.router, prefix="/api/manufacturing", tags=["订单与物料追溯"])
app.include_router(manufacturing_genealogy.router, prefix="/api/manufacturing", tags=["装配谱系"])
app.include_router(manufacturing_quarantine.router, prefix="/api/manufacturing", tags=["物料质量隔离"])
app.include_router(manufacturing_engineering.router, prefix="/api/manufacturing", tags=["工程资料"])
app.include_router(manufacturing_routes.router, prefix="/api/manufacturing", tags=["产品工艺版本"])
app.include_router(manufacturing_recovery.router, prefix="/api/manufacturing", tags=["备份恢复记录"])
app.include_router(manufacturing_lab.router, prefix="/api/manufacturing", tags=["实验室任务"])
app.include_router(manufacturing_rework.router, prefix="/api/manufacturing", tags=["返工计划"])
app.include_router(manufacturing_first_article.router, prefix="/api/manufacturing", tags=["首件关口"])
app.include_router(manufacturing_release.router, prefix="/api/manufacturing", tags=["最终放行"])
app.include_router(manufacturing_search.router, prefix="/api/manufacturing", tags=["全局查找"])
app.include_router(manufacturing_quality.router, prefix="/api/manufacturing", tags=["质量研判"])
app.include_router(manufacturing_products.router, prefix="/api/manufacturing", tags=["产品业务状态"])
app.include_router(manufacturing_tasks.router, prefix="/api/manufacturing", tags=["运营待办"])
app.include_router(manufacturing_energy.router, prefix="/api/manufacturing", tags=["能源计量"])
app.include_router(manufacturing_timeline.router, prefix="/api/manufacturing", tags=["全过程回放"])
app.include_router(manufacturing_interop.router, prefix="/api/manufacturing", tags=["接口预检"])
app.include_router(tour_tts.router, prefix="/api/tour", tags=["全局在线导览语音"])


@app.get("/")
def root():
    return {"message": "金蝶ERP系统 API 运行中", "docs": "/docs"}

app.include_router(manufacturing_customers.router, prefix="/api/manufacturing", tags=["制造-客户授权"])
app.include_router(customer_portal.router, prefix="/api/customer", tags=["客户交付空间"])
app.include_router(manufacturing_spares.router, prefix="/api/manufacturing", tags=["设备备件协同"])
app.include_router(manufacturing_environment.router, prefix="/api/manufacturing", tags=["环境与ESD原始证据"])

# Durable receipt scanning resumes after restart; no in-memory-only delivery queue.
import asyncio,os
@app.on_event('startup')
async def start_stock_bridge():
    from app.manufacturing.stock_bridge_runtime import BridgeMonitor
    enabled=os.environ.get('HM_STOCK_BRIDGE_ENABLED','1')=='1'
    app.state.stock_bridge_monitor=BridgeMonitor(enabled)
    app.state.stock_bridge_task=None
    if enabled:
        app.state.stock_bridge_task=asyncio.create_task(stock_bridge.m.run_worker(app.state.stock_bridge_monitor))
@app.on_event('shutdown')
async def stop_stock_bridge():
    task=getattr(app.state,'stock_bridge_task',None)
    if task:
        task.cancel()
        try:await task
        except asyncio.CancelledError:pass
