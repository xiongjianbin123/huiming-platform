"""Complete unit, board and package directory, including legal assembly candidates."""
import sqlite3
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.store import connection, now
from app.manufacturing import genealogy as g
from app.manufacturing.quarantine import blockers

router = APIRouter(route_class=PrivateRoute)
Kind = Literal['unit', 'board', 'package']
OBJECTS = """SELECT id,'unit' AS kind,id AS name,product_id AS part_no,'' AS version_label,
 lot,'' AS evidence,revision,status,created_at,order_ref FROM units
 UNION ALL SELECT id,kind,name,part_no,version_label,lot,evidence,revision,
 'recording' AS status,created_at,'' AS order_ref FROM trace_objects"""


@router.get('/genealogy/directory')
def directory(q: str = Query('', max_length=100), kind: Kind | None = None,
              offset: int = Query(0, ge=0, le=2147483647),
              parent_kind: Kind | None = None, parent_id: str = Query('', max_length=100),
              _user=Depends(get_current_wms_user)):
    if bool(parent_kind) != bool(parent_id):
        raise HTTPException(422, '装配候选需指定完整的上级对象')
    where = ["instr(lower(id||' '||name||' '||part_no||' '||version_label||' '||lot||' '||order_ref),lower(?))>0"]
    values = [q]
    if kind:
        where.append('kind=?'); values.append(kind)
    if parent_kind:
        # Type filtering precedes counting/paging; valid candidates cannot be hidden by other layers.
        where.append("kind='board'" if parent_kind == 'unit' else "kind IN ('unit','package')" if parent_kind == 'package' else '0')
        where.append('NOT (kind=? AND id=?)'); values.extend([parent_kind, parent_id])
    predicate = ' AND '.join(where)
    try:
        with connection() as db:
            db.execute('BEGIN')
            if parent_kind:
                g.node(db, parent_kind, parent_id)
            total = db.execute('SELECT COUNT(*) FROM ('+OBJECTS+') WHERE '+predicate, values).fetchone()[0]
            rows = db.execute('SELECT * FROM ('+OBJECTS+') WHERE '+predicate+' ORDER BY created_at DESC,kind,id LIMIT 25 OFFSET ?', [*values, offset]).fetchall()
            holds = blockers(db)
            items = [dict(row) | {'material_holds': holds.get(g.key(row['kind'], row['id']), [])} for row in rows]
            return {'items': items, 'total': total, 'offset': offset, 'limit': 25, 'has_more': offset+25 < total, 'observed_at': now()}
    except (sqlite3.DatabaseError, ValueError, TypeError, KeyError):
        raise HTTPException(503, '制造对象目录暂不可读取，请核查原记录后重试') from None
