# -*- coding: utf-8 -*-
"""
Excel数据导入脚本 — 使用实际列名映射
用法：在 backend/ 目录下运行：
    python scripts/import_excel.py
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from datetime import datetime, date

from app.database import SessionLocal, engine, Base
from app.models.forecast import Forecast
from app.models.purchase_request import PurchaseRequest
from app.models.purchase_receipt import PurchaseReceipt
from app.models.production_order import ProductionOrder
from app.models.material_requisition import MaterialRequisition
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.operation_plan import OperationPlan
from app.models.operation_report import OperationReport
from app.models.raw_material import RawMaterial
from app.models.finished_material import FinishedMaterial

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "excel")


def _d(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, (datetime, pd.Timestamp)):
        return val.date()
    if isinstance(val, date):
        return val
    try:
        return pd.to_datetime(str(val)).date()
    except Exception:
        return None


def _n(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, str):
        val = val.replace(',', '').replace('，', '').strip()
        if val in ('', '-'):
            return None
    try:
        return float(val)
    except Exception:
        return None


def _s(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ''
    return str(val).strip()


def _find_files(name_pattern):
    return [
        os.path.join(DATA_DIR, f)
        for f in sorted(os.listdir(DATA_DIR))
        if name_pattern in f and f.endswith('.xlsx')
    ]


# ──────────────────────────────────────────────────────────────
# 实际列名已确认，按列名直接映射
# ──────────────────────────────────────────────────────────────

def import_forecast(db):
    """
    实际列: 单据编号 单据类型 日期 单据状态 客户名称 物料编码 物料名称
            规格型号 单位 数量 预测开始日期 预测结束日期 计划跟踪号 执行数量
            关联数量 关联生产委外数量 备注 创建人 创建日期 审核人 审核日期
            预留类型 需求优先级
    """
    db.query(Forecast).delete()
    count = 0
    for path in _find_files('预测单'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            db.add(Forecast(
                单据编号=_s(r.get('单据编号')),
                单据类型=_s(r.get('单据类型')),
                日期=_d(r.get('日期')),
                单据状态=_s(r.get('单据状态')) or '草稿',
                客户名称=_s(r.get('客户名称')),
                物料编码=_s(r.get('物料编码')),
                物料名称=_s(r.get('物料名称')),
                规格型号=_s(r.get('规格型号')),
                单位=_s(r.get('单位')),
                数量=_n(r.get('数量')),
                预测开始日期=_d(r.get('预测开始日期')),
                预测结束日期=_d(r.get('预测结束日期')),
                计划跟踪号=_s(r.get('计划跟踪号')),
                执行数量=_n(r.get('执行数量')),
                关联数量=_n(r.get('关联数量')),
                关联生产委外数量=_n(r.get('关联生产委外数量')),
                备注=_s(r.get('备注')),
                创建人=_s(r.get('创建人')),
                创建日期=_d(r.get('创建日期')),
                审核人=_s(r.get('审核人')),
                审核日期=_d(r.get('审核日期')),
                预留类型=_s(r.get('预留类型')),
                需求优先级=int(_n(r.get('需求优先级')) or 0),
            ))
            count += 1
    db.commit()
    print(f"  [OK] 预测单  {count} 条")


def import_purchase_request(db):
    """
    实际列: 单据类型 单据编号 数据状态 关闭状态 申请日期 物料编码 物料名称
            申请数量 批准数量 到货日期
    """
    db.query(PurchaseRequest).delete()
    count = 0
    for path in _find_files('采购申请单'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            db.add(PurchaseRequest(
                采购申请单号=_s(r.get('单据编号')),
                采购员='',
                物料编码=_s(r.get('物料编码')),
                物料名称=_s(r.get('物料名称')),
                申请数量=_n(r.get('申请数量')),
                采购员备注=_s(r.get('单据类型')),
                创建人='',
                创建日期=_d(r.get('申请日期')),
                单据状态=_s(r.get('数据状态')) or '草稿',
            ))
            count += 1
    db.commit()
    print(f"  [OK] 采购申请单  {count} 条")


def import_purchase_receipt(db):
    """
    实际列: 单据编号 入库日期 供应商 单据状态 物料编码 物料名称
            库存单位 实收数量 批号 仓库 仓位
    """
    db.query(PurchaseReceipt).delete()
    count = 0
    for path in _find_files('采购入库单'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            qty = _n(r.get('实收数量'))
            db.add(PurchaseReceipt(
                采购入库单号=_s(r.get('单据编号')),
                物料编码=_s(r.get('物料编码')),
                物料名称=_s(r.get('物料名称')),
                规格型号='',
                收货数量=qty,
                合格数量=qty,
                不合格数量=0,
                采购单号='',
                创建人=_s(r.get('供应商')),
                创建日期=_d(r.get('入库日期')),
                单据状态=_s(r.get('单据状态')) or '已审核',
            ))
            count += 1
    db.commit()
    print(f"  [OK] 采购入库单  {count} 条")


def import_production_order(db):
    """
    实际列: 单据编号 单据类型 单据日期 单据状态 产品类型 物料编码 物料名称
            规格型号 生产车间 单位 数量 业务状态 领料状态
    """
    db.query(ProductionOrder).delete()
    count = 0
    for path in _find_files('生产订单'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            # 业务状态: 开工/计划确认/已完工 → 我们的: 生产中/待生产/已完成
            biz = _s(r.get('业务状态'))
            status_map = {'开工': '生产中', '计划确认': '待生产', '已完工': '已完成', '全部完工': '已完成'}
            status = status_map.get(biz, '待生产')
            db.add(ProductionOrder(
                生产订单号=_s(r.get('单据编号')),
                产品编码=_s(r.get('物料编码')),
                产品名称=_s(r.get('物料名称')),
                规格型号=_s(r.get('规格型号')),
                订单数量=_n(r.get('数量')),
                计划开始日期=_d(r.get('单据日期')),
                计划完成日期=None,
                实际开始日期=None,
                实际完成日期=None,
                生产状态=status,
                创建人='',
                创建日期=_d(r.get('单据日期')),
                备注=_s(r.get('单据类型')),
            ))
            count += 1
    db.commit()
    print(f"  [OK] 生产订单  {count} 条")


def import_material_requisition(db):
    """
    实际列: 单据编号 日期 单据状态 物料编码 物料名称 车间 规格型号 单位
            申请数量 实发数量 仓库
    """
    db.query(MaterialRequisition).delete()
    count = 0
    for path in _find_files('生产领料单'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            db.add(MaterialRequisition(
                领料单号=_s(r.get('单据编号')),
                生产订单号='',  # Excel 中无此列
                物料编码=_s(r.get('物料编码')),
                物料名称=_s(r.get('物料名称')),
                规格型号=_s(r.get('规格型号')),
                领料数量=_n(r.get('申请数量')),
                实领数量=_n(r.get('实发数量')),
                创建人='',
                创建日期=_d(r.get('日期')),
                仓库=_s(r.get('仓库')),
                备注=_s(r.get('车间')),
                单据状态=_s(r.get('单据状态')) or '已领料',
            ))
            count += 1
    db.commit()
    print(f"  [OK] 生产领料单  {count} 条")


def import_bom(db):
    """
    实际列: BOM版本 BOM简称 BOM分类 父项物料编码 物料名称 规格型号 数据状态
            项次 子项物料编码 子项物料名称 子项规格型号 供应类型 子项单位
            用量:分子 用量:分母
    """
    db.query(BOM).delete()
    count = 0
    for path in _find_files('物料清单'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            db.add(BOM(
                物料编码=_s(r.get('子项物料编码')),
                物料名称=_s(r.get('子项物料名称')),
                规格型号=_s(r.get('子项规格型号')),
                单位=_s(r.get('子项单位')),
                生产产品编码=_s(r.get('父项物料编码')),
                生产产品名称=_s(r.get('物料名称')),
                生产产品规格型号=_s(r.get('规格型号')),
                用量=_n(r.get('用量:分子')),
                损耗率=0,
                开始日期=None,
                结束日期=None,
                创建人='',
                创建日期=None,
                修改人='',
                修改日期=None,
            ))
            count += 1
    db.commit()
    print(f"  [OK] 物料清单BOM  {count} 条")


def import_inventory(db):
    """
    实际列: 物料编码 物料名称 规格型号 仓库名称 批号 库存主单位
            库存量(主单位) 可用量(主单位) 库存状态 ...
    """
    db.query(Inventory).delete()
    count = 0
    for path in _find_files('即时库存'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            现有 = _n(r.get('库存量(主单位)'))
            可用 = _n(r.get('可用量(主单位)'))
            db.add(Inventory(
                物料编码=_s(r.get('物料编码')),
                物料名称=_s(r.get('物料名称')),
                规格型号=_s(r.get('规格型号')),
                单位=_s(r.get('库存主单位')),
                仓库编码='',
                仓库名称=_s(r.get('仓库名称')),
                库位=_s(r.get('批号')),
                现有数量=现有,
                待入库数量=0,
                待出库数量=0,
                可用库存=可用,
                冻结数量=0,
                创建日期=None,
            ))
            count += 1
    db.commit()
    print(f"  [OK] 即时库存  {count} 条")


def import_operation_plan(db):
    """
    实际列: 生产车间 生产订单编号 单据状态 产品编码 产品名称 规格型号
            单据编号 计划类型 序列号 工序号 工序数量 合格数量 废品数量
            损耗数量 加工车间 作业 状态 计划开始时间 计划结束时间 工序委外业务方式
    """
    db.query(OperationPlan).delete()
    count = 0
    for path in _find_files('工序计划'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            状态raw = _s(r.get('状态') or r.get('单据状态'))
            status_map = {'已审核': '执行中', '已完成': '已完成', '暂挂': '待执行'}
            status = status_map.get(状态raw, '待执行')
            db.add(OperationPlan(
                工序计划号=_s(r.get('单据编号')),
                生产订单号=_s(r.get('生产订单编号')),
                工序号=_s(r.get('序列号')),
                工序名称=_s(r.get('作业')),
                工序描述=_s(r.get('工序号')),
                计划人员='',
                计划工时=None,
                计划开始日期=_d(r.get('计划开始时间')),
                计划完成日期=_d(r.get('计划结束时间')),
                工位编码='',
                工位名称=_s(r.get('加工车间')),
                设备编码='',
                设备名称='',
                工序成本=None,
                工序状态=status,
                优先级=0,
                创建人='',
                创建日期=None,
            ))
            count += 1
    db.commit()
    print(f"  [OK] 工序计划  {count} 条")


def import_operation_report(db):
    """
    实际列: 单据编号 单据类型 单据日期 单据状态 加工车间 生产订单编号
            工序序列 工序号 工序说明 合格数量 工废数量 料废数量 待返修数量
            完工数量 工序单位 班次 班组 资源 设备 检验员
    """
    db.query(OperationReport).delete()
    count = 0
    for path in _find_files('工序汇报'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            合格 = _n(r.get('合格数量'))
            不合格 = (_n(r.get('工废数量')) or 0) + (_n(r.get('料废数量')) or 0)
            db.add(OperationReport(
                汇报单号=_s(r.get('单据编号')),
                工序计划号='',
                生产订单号=_s(r.get('生产订单编号')),
                工序号=_s(r.get('工序序列')),
                工序名称=_s(r.get('工序号')),
                汇报人员=_s(r.get('检验员')),
                实际工时=None,
                实际开始日期=_d(r.get('单据日期')),
                实际完成日期=_d(r.get('单据日期')),
                合格数量=合格,
                不合格数量=不合格,
                工序成本=None,
                工序状态=_s(r.get('单据状态')),
                工位编码='',
                工位名称=_s(r.get('加工车间')),
                完成进度=100 if _s(r.get('单据状态')) == '已审核' else 0,
                创建人='',
                创建日期=_d(r.get('单据日期')),
            ))
            count += 1
    db.commit()
    print(f"  [OK] 工序汇报  {count} 条")


def import_raw_material(db):
    """
    实际列: 编码 名称 规格型号 数据状态 禁用状态 物料属性 基本单位 已使用
    """
    db.query(RawMaterial).delete()
    count = 0
    seen = set()
    for path in _find_files('物料原料01'):
        df = pd.read_excel(path)
        for _, r in df.iterrows():
            code = _s(r.get('编码'))
            if code in seen:
                continue
            seen.add(code)
            db.add(RawMaterial(
                编码=code,
                名称=_s(r.get('名称')),
                规格型号=_s(r.get('规格型号')),
                数据状态=_s(r.get('数据状态')),
                禁用状态=_s(r.get('禁用状态')),
                物料属性=_s(r.get('物料属性')),
                基本单位=_s(r.get('基本单位')),
                已使用=_s(r.get('已使用')),
            ))
            count += 1
    db.commit()
    print(f"  [OK] 物料原料  {count} 条")


def import_finished_material(db):
    """
    成品文件为树形结构，第一行是描述行，跳过。
    实际列: FBillHead(BOS_FORMGROUP) FParentId FNumber FName#2052 FDescription#2052
    分类行: FParentId=NaN (顶层类别)
    物料行: FParentId有值
    """
    db.query(FinishedMaterial).delete()
    count = 0
    for path in _find_files('物料成品'):
        df = pd.read_excel(path)
        # 第一行是列描述，跳过
        df = df.iloc[1:].reset_index(drop=True)
        # 建立类别映射: 编码 → 名称
        cat_map = {}
        for _, r in df.iterrows():
            parent = r.get('FParentId')
            if pd.isna(parent) or parent is None:
                cat_map[_s(r.get('FNumber'))] = _s(r.get('FName#2052'))
        # 导入物料行
        for _, r in df.iterrows():
            parent = r.get('FParentId')
            if pd.isna(parent) or parent is None:
                continue  # 跳过分类行
            cat_code = _s(parent)
            db.add(FinishedMaterial(
                编码=_s(r.get('FNumber')),
                名称=_s(r.get('FName#2052')),
                描述=_s(r.get('FDescription#2052')),
                类别编码=cat_code,
                类别名称=cat_map.get(cat_code, ''),
            ))
            count += 1
    db.commit()
    print(f"  [OK] 物料成品  {count} 条")


def main():
    print(f"\n数据目录: {DATA_DIR}")
    if not os.path.isdir(DATA_DIR):
        print(f"错误：数据目录不存在")
        sys.exit(1)

    print("正在初始化数据库表结构...")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        print("\n开始导入数据：")
        import_bom(db)
        import_inventory(db)
        import_forecast(db)
        import_purchase_request(db)
        import_purchase_receipt(db)
        import_production_order(db)
        import_material_requisition(db)
        import_operation_plan(db)
        import_operation_report(db)
        import_raw_material(db)
        import_finished_material(db)
        print("\n[OK] 全部数据导入完成！")
    except Exception as e:
        db.rollback()
        print(f"\n[FAIL] 导入失败: {e}")
        import traceback; traceback.print_exc()
        raise
    finally:
        db.close()


if __name__ == '__main__':
    main()
