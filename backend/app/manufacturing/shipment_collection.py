"""Explicit selected-box exports, with complete immutable per-item history."""
from app.manufacturing import shipment_ledger as ledger,shipments as m,shipment_scan
from app.manufacturing.sources import fingerprint


def read(db,wms,mf,user,body):
    m.actor(wms,user);book=ledger.book(db)
    boxes=[];labels=[]
    for ident in body.box_ids:
        d=m.view(db,wms,mf,ident,user,book)
        # The export is lossless, independent of the paged screen history.
        d['events']=book['boxes'][ident]['events']
        boxes.append(d)
        if body.purpose=='labels':labels.append(shipment_scan.label(db,wms,mf,user,ident,book=book))
    # Include every connected ancestor/successor for offline traceability, even
    # when the operator selected only the newest box. Never silently truncate.
    related=[]
    if body.purpose=='manifest':
        relations={ident:set() for ident in book['boxes']}
        for ident,b in book['boxes'].items():
            links=book['repacking'].get(ident,{'from':[],'into':[]})
            neighbors={x['id'] for side in links.values() for x in side}
            neighbors.update(i['origin_box_id'] for i in b['fields']['items'] if i['origin_box_id'])
            for other in neighbors:relations[ident].add(other);relations[other].add(ident)
        seen=set(body.box_ids);queue=list(body.box_ids)
        for ident in queue:
            for other in sorted(relations[ident]-seen):seen.add(other);queue.append(other)
        for ident in queue:
            if ident in body.box_ids:continue
            b=book['boxes'][ident]
            related.append(ledger.summary(b)|{'fields':b['fields'],'frozen_source':b['source'],'events':b['events'],
                'receipts':b['receipts'],'repacking':book['repacking'].get(ident,{'from':[],'into':[]}),
                'fingerprint':b['fingerprint'],'basis':'关联箱完整冻结履历；当前放行依据需回到原箱重新核对。'})
    return {'schema_version':1,'purpose':body.purpose,'box_ids':body.box_ids,'boxes':boxes,'labels':labels,'related_boxes':related,
            'checked_at':m.c.stamp(),'fingerprint':fingerprint({'book':book['fingerprint'],'ids':body.box_ids}),
            'basis':'明确所选箱的当前核对快照；包含完整动作、原出库行、逐件SN、拆箱去向及补发指针。导出不改变库存或签收。'}
