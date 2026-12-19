"""Import published Xuan hardware entries and factual specification tables from Huitone."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from PIL import Image
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'https://www.huitone.com/pages/product/product-xuan.html'
FAMILIES = {'xuanming': '玄铭', 'xuanqi': '玄锜', 'xuankun': '玄鲲', 'xuanyu': '玄御', 'xuanyu1': '玄宇', 'xuanli': '玄缡'}
LEGACY = {'xuanqi-fhglzd': 'XQ-FHZD-01', 'xuanming-zbtxmz-device1': 'D-SM-DW-HTGX', 'xuanli-zncgq-device9': 'XL-SEN-WS01'}
MODELS = r'(?:HTGX-XY-\d+|XL-SEN-[A-Z0-9]+|XYV-[A-Z0-9/().-]+|HTXM-[A-Z0-9]+|HTWG-[A-Z0-9-]+|CU-HTGX-\d+|[DT]-SM-DW-HTGX|JBD-SM-DW-HTGX|ZC-SM-DW-HTGX|XQ-[A-Z0-9-]+|XK-[A-Z0-9]+)'


def clean(element):
    return re.sub(r'\s+', ' ', element.get_text(' ', strip=True)).strip()


def parse_products(html, legacy):
    soup = BeautifulSoup(html, 'html.parser')
    titles = {}
    published = set()
    for link in soup.select('a[href*="product-xuan.html#"]'):
        anchor = link['href'].split('#')[-1]
        published.add(anchor)
        if link.parent.get('title'):
            titles[anchor] = link.parent['title'].strip()
        elif anchor not in titles:
            titles[anchor] = clean(link)
    products, excluded = [], []
    for device in soup.select('.device-content'):
        anchor = next((c[:-8] for c in device.get('class', []) if c.startswith('xuan') and c.endswith('-content')), None)
        if not anchor:
            continue
        if anchor not in published:
            excluded.append(anchor)
            continue
        tabs = device.select('.customtab-item-content')
        assert tabs, anchor
        overview = tabs[0]
        title = titles[anchor]
        family = FAMILIES[anchor.split('-')[0]]
        candidates = re.findall(MODELS, clean(overview))
        model = candidates[0] if candidates else ''
        gallery = list(dict.fromkeys(Path(urlparse(i.get('src', '')).path).name for i in overview.select('img') if i.get('src', '').startswith('./images/gs-')))
        assert gallery, anchor
        product_id = LEGACY.get(anchor) or (model if model and re.fullmatch(r'[A-Z0-9.-]+', model) else 'XUAN-' + anchor.upper())
        feature_titles = [clean(item) for item in device.select('.feature-box-title')]
        # Concise factual summary; marketing prose is not copied into the UI.
        functions = {'xuanming': '电力通信与工业网络连接', 'xuanqi': '电力采集、监测与终端管理', 'xuankun': '视频会议与视音频协作', 'xuanyu': '低空安全监测与授时保护', 'xuanyu1': '电力现场图像监测', 'xuanli': '现场状态感知与数据采集'}
        intro = title + '，用于' + functions[anchor.split('-')[0]] + '。'
        tables = []
        labels = [clean(x) for x in device.select('.customtab-header .customtab-item')]
        for index, tab in enumerate(tabs):
            for table in tab.select('table'):
                rows = []
                for tr in table.select('tr'):
                    cells = [{'text': clean(c), 'colSpan': int(c.get('colspan', 1)), 'rowSpan': int(c.get('rowspan', 1))} for c in tr.find_all(['td', 'th'], recursive=False)]
                    if cells:
                        rows.append(cells)
                if rows:
                    tables.append({'title': labels[index] if index < len(labels) else '产品参数', 'rows': rows})
        diagrams = list(dict.fromkeys(Path(urlparse(i.get('src', '')).path).name for i in device.select('img') if i.get('src', '').startswith('./images/zw-')))
        record = dict(legacy.get(product_id, {}))
        record.update(id=product_id, name=record.get('name', title), official_name=title, family=family, model=model, image=gallery[0], gallery=gallery, description=record.get('description', intro), intro=intro, tags=feature_titles[:4], features=feature_titles, tables=tables, diagrams=diagrams, source_anchor=anchor, source_url=SOURCE + '#' + anchor, route_status=record.get('route_status', 'pending'))
        products.append(record)
    assert len(products) == len(published), (len(products), len(published))
    assert len({p['id'] for p in products}) == len(products)
    # Retain the original three stable IDs, names, images and initial selection order.
    old_order = {k: i for i, k in enumerate(legacy)}
    source_order = {p['id']: i for i, p in enumerate(products)}
    products.sort(key=lambda p: (0, old_order[p['id']]) if p['id'] in old_order else (1, source_order[p['id']]))
    return products, excluded


def parse_standalone(html):
    soup = BeautifulSoup(html, 'html.parser')
    title = clean(soup.select_one('.title'))
    family, name = title.split('-', 1)
    pages = {'云网融合智能边缘网关': ('product-xuanqi', '连接工业设备与边缘计算平台。', ['开放硬件架构', '开放软件架构', 'OT与ICT融合', 'SDEC敏捷部署']), '汇聚分流设备': ('product-xuanyi', '提供网络流量采集、深度检测与运行监测。', ['网络流量采集', '深度检测', '网络运行监测', '统计与展现'])}
    page, intro, features = pages[name]
    sections = soup.select('.product-section')
    gallery = list(dict.fromkeys(Path(i['src']).name for section in sections for i in section.select('img[src]') if 'placeholder' in i['src']))
    assert gallery, name
    tables = []
    if page == 'product-xuanqi':
        text = soup.get_text(' ', strip=True)
        values = [('总线', 'PCIe3.0'), ('通信架构', 'PISA'), ('操作系统', 'Linux'), ('应用部署', '容器微服务')]
        assert all(value in text for _, value in values)
        tables = [{'title': '架构与部署', 'rows': [[{'text': key, 'colSpan': 1, 'rowSpan': 1}, {'text': value, 'colSpan': 1, 'rowSpan': 1}] for key, value in values]}]
    return {'id': 'XUAN-' + page.upper(), 'name': name, 'official_name': name, 'family': family, 'model': '', 'image': gallery[0], 'gallery': gallery, 'description': intro, 'intro': intro, 'tags': features[:4], 'features': features, 'tables': tables, 'diagrams': [], 'source_anchor': page, 'source_url': urljoin(SOURCE, page + '.html'), 'image_kind': 'solution', 'route_status': 'pending'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--html', type=Path, required=True)
    parser.add_argument('--factory-root', type=Path, required=True)
    parser.add_argument('--extra-page', type=Path, action='append', default=[])
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    catalog_path = ROOT / 'backend/app/manufacturing/catalog.json'
    catalog = json.loads(catalog_path.read_text())
    legacy = {p['id']: p for p in catalog['products'] if p['id'] in LEGACY.values()}
    assert set(legacy) == set(LEGACY.values())
    raw = args.html.read_bytes()
    products, excluded = parse_products(raw, legacy)
    extra_sources = []
    for path in args.extra_page:
        data = path.read_bytes()
        product = parse_standalone(data)
        assert Path(urlparse(product['source_url']).path).name in raw.decode('utf-8'), 'standalone page must be publicly linked'
        products.append(product)
        extra_sources.append({'url': product['source_url'], 'sha256': hashlib.sha256(data).hexdigest(), 'file': path.name})
    report = {'source_url': SOURCE, 'checked_on': '2026-10-12', 'source_sha256': hashlib.sha256(raw).hexdigest(), 'extra_sources': extra_sources, 'products': len(products), 'families': dict(Counter(p['family'] for p in products)), 'excluded_unpublished': excluded, 'missing_models': [p['source_anchor'] for p in products if not p['model']], 'assets': []}
    cache = Path('/private/tmp/huiming-xuan-product-assets')
    cache.mkdir(exist_ok=True)
    names = sorted({name for p in products for name in p['gallery'] + p['diagrams']})
    session = requests.Session()
    session.mount('https://', HTTPAdapter(max_retries=Retry(total=3, backoff_factor=.5, status_forcelist=[429, 500, 502, 503, 504])))
    for name in names:
        assert re.fullmatch(r'[a-zA-Z0-9_.-]+\.(png|jpg|jpeg)', name), name
        target = cache / name
        url = urljoin(SOURCE, './images/' + name)
        valid = False
        if target.exists():
            try:
                with Image.open(target) as image:
                    image.verify()
                valid = True
            except OSError:
                pass
        if not valid:
            partial = target.with_suffix(target.suffix + '.part')
            response = session.get(url, timeout=(10, 35))
            response.raise_for_status()
            partial.write_bytes(response.content)
            with Image.open(partial) as image:
                image.verify()
            partial.replace(target)
        with Image.open(target) as image:
            image.verify()
        report['assets'].append({'file': name, 'url': url, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(), 'bytes': target.stat().st_size})
    if args.apply:
        for folder in [ROOT / 'frontend/public/products', args.factory_root / 'public/products']:
            folder.mkdir(exist_ok=True, parents=True)
            for name in names:
                shutil.copyfile(cache / name, folder / name)
        encoded = json.dumps(products, ensure_ascii=False, indent=2) + '\n'
        (args.factory_root / 'public/data/products.json').write_text(encoded)
        (ROOT / 'frontend/public/product-catalog.json').write_text(encoded)
        catalog['products'] = products
        catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n')
        (ROOT / 'docs/sources').mkdir(exist_ok=True)
        shutil.copyfile(args.html, ROOT / 'docs/sources/huitone-xuan-20261012.html')
        for path in args.extra_page:
            shutil.copyfile(path, ROOT / 'docs/sources' / path.name)
        (ROOT / 'docs/acceptance/xuan-catalog-sync-20261012.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'assets'} | {'images': len(names)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
