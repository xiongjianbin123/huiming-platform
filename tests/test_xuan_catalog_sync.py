import hashlib
import json
from pathlib import Path
import sys
import unittest

from bs4 import BeautifulSoup
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
FACTORY=ROOT.parents[2]/'22、智能生产基地三维网站'/'app'
sys.path.insert(0,str(ROOT/'backend'))


class XuanCatalogSyncTest(unittest.TestCase):
    def setUp(self):
        self.products=json.loads((ROOT/'frontend/public/product-catalog.json').read_text())

    def test_every_published_hardware_entry_is_present_once_with_stable_legacy_ids(self):
        source=BeautifulSoup((ROOT/'docs/sources/huitone-xuan-20261012.html').read_bytes(),'html.parser')
        published={a['href'].split('#')[-1] for a in source.select('a[href*="product-xuan.html#"]')}
        standalone={'product-xuanqi','product-xuanyi'}
        self.assertEqual(published|standalone,{p['source_anchor'] for p in self.products})
        self.assertEqual(len(self.products),len({p['id'] for p in self.products}))
        self.assertEqual(len(self.products),39)
        self.assertEqual(len({p['family'] for p in self.products}),6)
        self.assertEqual([(p['id'],p['name']) for p in self.products[:3]], [('XQ-FHZD-01','负荷管理终端'),('D-SM-DW-HTGX','双模通信模块'),('XL-SEN-WS01','温湿度感知终端')])
        self.assertEqual([p['source_anchor'] for p in self.products if not p['model']],['xuanqi-fhglfzzz','product-xuanqi','product-xuanyi'])
        self.assertTrue(all(p['route_status']=='pending' for p in self.products))
        self.assertFalse(any(p['source_anchor'] in ['xuanli-zncgq-device3','xuanli-zncgq-device4'] for p in self.products))

    def test_catalog_and_every_original_image_are_equal_across_both_apps(self):
        self.assertEqual(self.products,json.loads((ROOT/'backend/app/manufacturing/catalog.json').read_text())['products'])
        self.assertEqual(self.products,json.loads((FACTORY/'public/data/products.json').read_text()))
        report=json.loads((ROOT/'docs/acceptance/xuan-catalog-sync-20261012.json').read_text())
        names={name for p in self.products for name in p['gallery']+p['diagrams']}
        self.assertEqual(names,{a['file'] for a in report['assets']})
        self.assertEqual(len(names),65)
        for asset in report['assets']:
            for folder in [ROOT/'frontend/public/products',FACTORY/'public/products']:
                path=folder/asset['file']
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),asset['sha256'])
                with Image.open(path) as image:image.verify()
        self.assertEqual(sum(len(p['tables']) for p in self.products),101)

    def test_standalone_hardware_pages_have_provenance_but_no_fabricated_model(self):
        from scripts.sync_xuan_products import parse_standalone
        for source in ['huitone-product-xuanqi-20261012.html','huitone-product-xuanyi-20261012.html']:
            record=parse_standalone((ROOT/'docs/sources'/source).read_bytes())
            self.assertEqual(record,next(p for p in self.products if p['id']==record['id']))
            self.assertEqual(record['model'],'')
            self.assertEqual(record['image_kind'],'solution')

    def test_actual_camera_model_with_slashes_is_searchable_and_links_to_its_archive(self):
        from app.manufacturing.search import STATIC,static_items
        _,_,_,fields,href=next(row for row in STATIC if row[0]=='product')
        camera=next(p for p in self.products if p['source_anchor']=='xuanyu1-aisxj-device3')
        needle=camera['model'].casefold()
        matches=static_items('product',self.products,fields,href,'factory_catalog',[needle],needle)
        self.assertEqual([m['id'] for m in matches],[camera['id']])
        self.assertIn('product='+camera['id'],matches[0]['href'])


if __name__=='__main__':unittest.main()
