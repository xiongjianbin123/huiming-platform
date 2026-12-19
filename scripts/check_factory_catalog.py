"""Read-only comparison with the 3D factory's canonical public object directory."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FACTORY = Path('/Users/xiongjianbin/MAC-400G/项目资料/个人自研软件/22、智能生产基地三维网站/app/public/data')
FIELDS = {
    'products': ('id', 'name', 'official_name', 'model', 'family', 'description', 'intro', 'image', 'gallery', 'tags', 'features', 'tables', 'diagrams', 'route_status', 'source_url', 'source_anchor'),
    'equipment': ('id', 'name', 'brand', 'model', 'sopId', 'zoneId', 'category', 'inspectionType', 'position', 'description', 'positionEvidence'),
    'processes': ('id', 'order', 'name', 'station', 'category', 'duration', 'note'),
    'zones': ('id', 'name', 'category', 'order'),
}
FILES = {'equipment': 'equipment.json', 'processes': 'sops.json', 'zones': 'zones.json', 'products': 'products.json'}

def compare(catalog, canonical):
    differences = []
    for kind, fields in FIELDS.items():
        left, right = {}, {}
        for records, target, side in ((catalog[kind], left, 'platform'), (canonical[kind], right, 'factory')):
            for record in records:
                key = record['id']
                if key in target:
                    differences.append({'kind': kind, 'id': key, 'field': 'id', 'reason': f'duplicate-{side}'})
                target[key] = record
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                differences.append({'kind': kind, 'id': key, 'field': 'id', 'reason': 'missing-platform' if key not in left else 'missing-factory'})
                continue
            for field in fields:
                if left[key].get(field) != right[key].get(field):
                    differences.append({'kind': kind, 'id': key, 'field': field, 'reason': 'different-value'})
        if kind == 'equipment':
            for record in catalog[kind]:
                for field, parent in (('sopId', 'processes'), ('zoneId', 'zones')):
                    value = record.get(field)
                    if value and value not in {item['id'] for item in catalog[parent]}:
                        differences.append({'kind': kind, 'id': record['id'], 'field': field, 'reason': 'unknown-reference'})
    return differences

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--factory-data', type=Path, default=DEFAULT_FACTORY)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    catalog_path = ROOT/'backend/app/manufacturing/catalog.json'
    catalog = json.loads(catalog_path.read_text())
    canonical = {kind: json.loads((args.factory_data/file).read_text()) for kind, file in FILES.items()}
    differences = compare(catalog, canonical)
    sources = {file: hashlib.sha256((args.factory_data/file).read_bytes()).hexdigest() for file in FILES.values()}
    report = {
        'basis': '3D factory IDs and public fields are canonical; public allowlisted platform projection only. Does not certify installed equipment or live state.',
        'factory_data': str(args.factory_data), 'factory_sha256': sources,
        'platform_sha256': hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
        'counts': {kind: len(catalog[kind]) for kind in FIELDS}, 'differences': differences,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'counts': report['counts'], 'differences': differences}, ensure_ascii=False))
    return 1 if differences else 0

if __name__ == '__main__':
    raise SystemExit(main())
