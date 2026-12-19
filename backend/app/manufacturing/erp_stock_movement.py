"""Legacy ERP confirmations share the stock writer and preserve frozen balances.

These guards do not substitute for future allocation/receipt workflows.
"""
from datetime import datetime
from decimal import localcontext
from zoneinfo import ZoneInfo
from app.models.inventory import Inventory
from app.manufacturing import material_issue as issue


def position(db, code, warehouse_code=None, warehouse_name=None, bin_name=None):
    if not isinstance(code,str) or not code.strip():
        issue.reject('原单料号缺失，未更改库存')
    query=db.query(Inventory).filter(Inventory.物料编码==code)
    for field,value in (('仓库编码',warehouse_code),('仓库名称',warehouse_name),('库位',bin_name)):
        if value is not None and str(value).strip():query=query.filter(getattr(Inventory,field)==value)
    rows=query.order_by(Inventory.id).all()
    if len(rows)!=1:
        issue.reject('原单没有唯一明确的库存位置，请核对仓库与库位；未选择首条或建立缺少单位的库存')
    stock=rows[0]
    if not issue.warehouse_key(stock)[1] or not stock.单位 or not stock.单位.strip():
        issue.reject('原库存仓库身份或单位缺失，未更改库存')
    issue.issue_capacity(stock)
    return stock


def change(db, stock, quantity, direction):
    qty=issue.amount(quantity,True)
    if direction==-1 and qty>issue.issue_capacity(stock):
        issue.reject('扣除冻结后的可出数量不足，退回冻结物料未放行')
    with localcontext() as context:
        context.prec=80
        expected=(issue.amount(stock.现有数量)+qty*direction,issue.amount(stock.可用库存)+qty*direction,issue.amount(stock.冻结数量))
        for value in expected:issue.amount(value)
        stock.现有数量,stock.可用库存=expected[:2]
        stock.修改日期=datetime.now(ZoneInfo('Asia/Shanghai')).date()
        db.flush();db.refresh(stock)
        if (stock.现有数量,stock.可用库存,stock.冻结数量)!=expected:
            issue.reject('库存数量未能精确保存，入出库事务已回滚')
