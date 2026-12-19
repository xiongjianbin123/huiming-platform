"""Evidence-based cumulative import-energy history; never sum overlapping meters."""
from datetime import datetime, timezone, time, timedelta, date
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from app.manufacturing.store import CATALOG, now

ZONES = {z['id']:z['name'] for z in CATALOG['zones']}
EQUIPMENT = {e['id']:e for e in CATALOG['equipment']}
BEIJING = ZoneInfo('Asia/Shanghai')


def instant(value):
    d = datetime.fromisoformat(value)
    if d.tzinfo is None or d.utcoffset() is None: raise ValueError('missing timezone')
    return d


def number(value):
    n = Decimal(value)
    if not n.is_finite() or n < 0 or n > Decimal('999999999999999.999999') or n.as_tuple().exponent < -6:
        raise ValueError('invalid counter')
    return n


def text(n):
    return format(n,'f').rstrip('0').rstrip('.') if '.' in format(n,'f') else format(n,'f')


def point(db,ident):
    r = db.execute('SELECT * FROM energy_meters WHERE id=?',(ident,)).fetchone()
    if not r: raise HTTPException(404,'计量点不存在')
    return dict(r)


def list_points(db,q='',offset=0,limit=25):
    sql = " FROM energy_meters m WHERE instr(lower(m.code||' '||m.title||' '||m.physical_serial||' '||m.zone_id||' '||m.equipment_id),lower(?))>0"
    total = db.execute('SELECT COUNT(*)'+sql,(q,)).fetchone()[0]
    rows = [dict(r) for r in db.execute('SELECT m.*,(SELECT COUNT(*) FROM energy_readings r WHERE r.meter_id=m.id) AS readings'+sql+' ORDER BY m.id DESC LIMIT ? OFFSET ?',(q,limit,offset))]
    return {'items':rows,'total':total,'offset':offset,'limit':limit,'has_more':offset+limit<total,
            'summary':{'points':db.execute('SELECT COUNT(*) FROM energy_meters').fetchone()[0],
                       'draft':db.execute("SELECT COUNT(*) FROM energy_meters WHERE status='draft'").fetchone()[0],
                       'with_readings':db.execute('SELECT COUNT(DISTINCT meter_id) FROM energy_readings').fetchone()[0]},
            'connection':'manual_only','checked_at':now()}


def detail(db,ident,start='',end='',offset=0,limit=25):
    p=point(db,ident)
    left=datetime.combine(date.fromisoformat(start),time.min,BEIJING) if start else None
    right=datetime.combine(date.fromisoformat(end)+timedelta(days=1),time.min,BEIJING) if end else None
    rows=[dict(r) for r in db.execute('SELECT r.*,v.evidence AS void_evidence,v.actor AS void_actor,v.created_at AS void_at FROM energy_readings r LEFT JOIN energy_reading_voids v ON v.reading_id=r.id WHERE r.meter_id=? ORDER BY r.occurred_at,r.id',(ident,))]
    actions=[dict(r) for r in db.execute('SELECT * FROM energy_meter_actions WHERE meter_id=? ORDER BY id',(ident,))]
    verification=next((a for a in actions if a['action']=='verify'),None)
    mapping_verified=verification is not None
    problems=[];valid=[];prepared=[]
    try:
        multiplier=Decimal(p['multiplier'])
        if not multiplier.is_finite() or not 0<multiplier<=1000000 or not 1<=p['max_interval_minutes']<=10080 or p['status'] not in ('draft','verified','retired'):
            raise ValueError('invalid configuration')
    except (ValueError,TypeError,ArithmeticError): raise HTTPException(409,'计量配置不可核对，请核查原登记') from None
    if p['zone_id'] not in ZONES or p['equipment_id'] and p['equipment_id'] not in EQUIPMENT: raise HTTPException(409,'计量点关联目录不可核对')
    for row in rows:
        row['interval']=None
        if row['void_at']:
            row['state']='void';prepared.append(row);continue
        try:
            d=instant(row['occurred_at']);n=number(row['counter'])
            if row['segment_start'] not in (0,1) or row['segment_start'] and len(row['segment_reason'].strip())<4: raise ValueError('invalid segment')
            row['state']='valid';row['mapping_review_after_reading']=bool(verification and instant(verification['created_at'])>d);valid.append((d,row,n))
        except (ValueError,TypeError,ArithmeticError):
            row['state']='unreadable';problems.append({'reading_id':row['id'],'reason':'时间、累计值或计量段依据不可核对'})
            # Unreadable chronology may hide a reset: never bridge across it.
        prepared.append(row)
    valid.sort(key=lambda entry:(entry[0],entry[1]['id']))
    previous=None;total=Decimal(0);covered=Decimal(0);eligible=0;excluded=0;breaks=0;selected=[]
    with localcontext() as ctx:
        ctx.prec=50
        for d,row,n in valid:
            state='initial';interval=None
            if previous:
                pd,pr,pn=previous;seconds=Decimal(str((d-pd).total_seconds()))
                if d==pd: state='duplicate_time'
                elif row['segment_start']: state='segment_start'
                elif n<pn: state='counter_decreased'
                elif seconds>Decimal(p['max_interval_minutes'])*60: state='gap'
                else:
                    consumption=(n-pn)*multiplier;hours=seconds/Decimal(3600)
                    interval={'from_id':pr['id'],'to_id':row['id'],'start':pr['occurred_at'],'end':row['occurred_at'],
                              'raw_delta':text(n-pn),'multiplier':p['multiplier'],'kwh':text(consumption),
                              'hours':text(hours.quantize(Decimal('.000001'))),'average_kw':text((consumption/hours).quantize(Decimal('.000001')))}
                    if not mapping_verified: state='mapping_unverified';interval=None
                    elif problems: state='incomplete_history';interval=None
                    elif (left and pd<left) or (right and d>right):
                        state='outside_window';interval=None
                        if (left and pd<left<d) or (right and pd<right<d): excluded+=1
                    else:state='covered';total+=consumption;covered+=hours;eligible+=1;selected.append(interval)
            if state in ('segment_start','counter_decreased','gap','duplicate_time'):breaks+=1
            row['interval']=interval;row['interval_state']=state
            previous=(d,row,n)
    # Duplicate times make the whole analysis ambiguous, including adjacent intervals.
    duplicates=any(r.get('interval_state')=='duplicate_time' for r in prepared)
    if duplicates:
        problems.append({'reading_id':None,'reason':'存在同一发生时刻的有效读数，计量次序待核查'})
        for row in prepared: row['interval']=None
    visible=[r for r in prepared if not start and not end or _in_window(r,left,right)]
    def chronology(r):
        try:return instant(r['occurred_at']),r['id']
        except (ValueError,TypeError):return datetime.max.replace(tzinfo=timezone.utc),r['id']
    visible.sort(key=chronology,reverse=True)
    first=selected[0]['start'] if selected and not problems else None
    last=selected[-1]['end'] if selected and not problems else None
    return p|{'unit':'kWh','register_kind':'正向有功累计电量','source':'manual','zone_name':ZONES[p['zone_id']],
              'equipment_name':EQUIPMENT.get(p['equipment_id'],{}).get('name',''),
              'actions':actions,'mapping_verified':mapping_verified,
              'readings':visible[offset:offset+limit],'total_readings':len(rows),'filtered_readings':len(visible),'offset':offset,'limit':limit,'has_more':offset+limit<len(visible),
              'analysis':{'kwh':text(total) if eligible and not problems else None,'covered_hours':text(covered.quantize(Decimal('.000001'))) if eligible and not problems else None,
                          'intervals':eligible if not problems else None,'breaks':breaks,'boundary_excluded':excluded,
                          'coverage_start':first,'coverage_end':last,'partial':bool(problems),'problems':problems,
                          'start':start,'end':end,'latest_observed_at':valid[-1][0].isoformat() if valid else None},
              'checked_at':now(),'basis':'单一计量点按相邻有效累计读数差乘固定倍率计算。只纳入完整落在所选时间范围内、映射已核对且未跨计量段或超出登记间隔的区间。不按日分摊，不加总上下级电表；平均功率不代表瞬时功率。'}


def _in_window(r,left,right):
    try:
        d=instant(r['occurred_at'])
        return (left is None or d>=left) and (right is None or d<=right)
    except (ValueError,TypeError):
        return True
