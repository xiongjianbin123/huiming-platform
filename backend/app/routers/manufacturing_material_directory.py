"""Paged material lot directory; source failures remain visible, never usable candidates."""
import sqlite3
from fastapi import APIRouter, Depends, HTTPException, Query
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.store import connection, now
from app.manufacturing.material_source import source_snapshot
router=APIRouter(route_class=PrivateRoute)

@router.get('/materials/directory')
def directory(q: str=Query('',max_length=100), offset: int=Query(0,ge=0,le=2147483647),
              _user=Depends(get_current_wms_user)):
    needle='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
    where="""(CAST(l.id AS TEXT)||' '||l.supplier||' '||l.supplier_lot||' '||
      COALESCE(CASE WHEN json_valid(l.source_snapshot) THEN json_extract(l.source_snapshot,'$.code') END,'')||' '||
      COALESCE(CASE WHEN json_valid(l.source_snapshot) THEN json_extract(l.source_snapshot,'$.name') END,'')) LIKE ? ESCAPE '\\'"""
    try:
        with connection() as db:
            db.execute('BEGIN')
            total=db.execute('SELECT COUNT(*) FROM material_lots l WHERE '+where,(needle,)).fetchone()[0]
            rows=db.execute("SELECT l.*, (SELECT id FROM material_holds h WHERE h.lot_id=l.id AND h.status!='closed' ORDER BY id DESC LIMIT 1) AS active_hold_id FROM material_lots l WHERE "+where+' ORDER BY l.id DESC LIMIT 25 OFFSET ?',(needle,offset)).fetchall()
            items=[]
            for row in rows:
                item=dict(row)
                try:
                    source=source_snapshot(item['source_snapshot'])
                    item.update(source_snapshot=source,source_readable=True)
                except (ValueError,TypeError):
                    item.update(source_snapshot={'source':item['source'],'id':item['source_id'],'code':'','name':'原物料依据待核查','unit':item['unit'],'model':'','location':'','quantity':None},source_readable=False)
                items.append(item)
            return {'items':items,'total':total,'offset':offset,'limit':25,'has_more':offset+25<total,'observed_at':now()}
    except sqlite3.DatabaseError:
        raise HTTPException(503,'物料批次目录暂不可读取，请重试') from None
