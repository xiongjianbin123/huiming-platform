import json
import os
import sqlite3
from threading import Lock
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name('catalog.json').read_text())

SCHEMA = '''
CREATE TABLE IF NOT EXISTS handling_packages (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 code TEXT NOT NULL UNIQUE, lot_id INTEGER NOT NULL REFERENCES material_lots(id),
 payload TEXT NOT NULL, lot_snapshot TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS handling_records (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 package_id INTEGER NOT NULL REFERENCES handling_packages(id), payload TEXT NOT NULL,
 package_snapshot TEXT NOT NULL, catalog_snapshot TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending', revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS handling_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 record_id INTEGER NOT NULL REFERENCES handling_records(id), payload TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL, previous_sha256 TEXT NOT NULL, content_sha256 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS handling_records_by_package ON handling_records(package_id,id);
CREATE INDEX IF NOT EXISTS handling_actions_by_record ON handling_actions(record_id,id);
CREATE TABLE IF NOT EXISTS monitoring_connections (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 payload TEXT NOT NULL, catalog_snapshot TEXT NOT NULL, catalog_source_sha256 TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
 revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS monitoring_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 connection_id INTEGER NOT NULL REFERENCES monitoring_connections(id), revision INTEGER NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
 previous_sha256 TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 UNIQUE(connection_id,revision)
);
CREATE INDEX IF NOT EXISTS monitoring_actions_by_connection ON monitoring_actions(connection_id,id);
CREATE TABLE IF NOT EXISTS responsibility_records (
 id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, object_id INTEGER NOT NULL,
 source_identity TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 identity_sha256 TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
 UNIQUE(kind,object_id)
);
CREATE TABLE IF NOT EXISTS responsibility_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 record_id INTEGER NOT NULL REFERENCES responsibility_records(id), revision INTEGER NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
 previous_sha256 TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 UNIQUE(record_id,revision)
);
CREATE INDEX IF NOT EXISTS responsibility_actions_by_record ON responsibility_actions(record_id,id);
CREATE TABLE IF NOT EXISTS attention_preferences (
 id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, kind TEXT NOT NULL,
 object_id INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, identity_sha256 TEXT NOT NULL,
 UNIQUE(username,kind,object_id)
);
CREATE TABLE IF NOT EXISTS attention_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 preference_id INTEGER NOT NULL REFERENCES attention_preferences(id), revision INTEGER NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
 previous_sha256 TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 UNIQUE(preference_id,revision)
);
CREATE INDEX IF NOT EXISTS attention_actions_by_preference ON attention_actions(preference_id,id);
CREATE TABLE IF NOT EXISTS environment_points (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE, code TEXT NOT NULL UNIQUE,
 payload TEXT NOT NULL, content_sha256 TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
 revision INTEGER NOT NULL DEFAULT 0, created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS environment_point_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 point_id INTEGER NOT NULL REFERENCES environment_points(id), payload TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS environment_observations (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 point_id INTEGER NOT NULL REFERENCES environment_points(id), payload TEXT NOT NULL, point_snapshot TEXT NOT NULL,
 content_sha256 TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS environment_observation_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 observation_id INTEGER NOT NULL REFERENCES environment_observations(id), payload TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS environment_observations_by_point ON environment_observations(point_id,id);
CREATE INDEX IF NOT EXISTS environment_observation_actions_by_observation ON environment_observation_actions(observation_id,id);
CREATE TABLE IF NOT EXISTS spare_mappings (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 payload TEXT NOT NULL, source_snapshot TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spare_mapping_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 mapping_id INTEGER NOT NULL REFERENCES spare_mappings(id), payload TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spare_plans (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 mapping_id INTEGER NOT NULL REFERENCES spare_mappings(id), task_id INTEGER NOT NULL REFERENCES care_tasks(id),
 payload TEXT NOT NULL, mapping_sha256 TEXT NOT NULL, task_snapshot TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'planned', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spare_plan_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 plan_id INTEGER NOT NULL REFERENCES spare_plans(id), payload TEXT NOT NULL, source_snapshot TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS spare_plans_by_mapping ON spare_plans(mapping_id,id);
CREATE INDEX IF NOT EXISTS spare_plan_actions_by_plan ON spare_plan_actions(plan_id,id);
CREATE TABLE IF NOT EXISTS units (
 id TEXT PRIMARY KEY, product_id TEXT NOT NULL, lot TEXT NOT NULL,
 order_ref TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'recording',
 created_at TEXT NOT NULL, created_by TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, unit_id TEXT NOT NULL REFERENCES units(id),
 request_id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, created_at TEXT NOT NULL, actor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS issues (
 id INTEGER PRIMARY KEY AUTOINCREMENT, unit_id TEXT NOT NULL REFERENCES units(id),
 event_id INTEGER NOT NULL UNIQUE REFERENCES events(id), title TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'open', owner TEXT NOT NULL DEFAULT '',
 evidence TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, object_type TEXT NOT NULL, object_id TEXT NOT NULL,
 action TEXT NOT NULL, detail TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS care_tasks (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 equipment_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
 owner TEXT NOT NULL, due_date TEXT NOT NULL, evidence TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'planned', revision INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS care_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL REFERENCES care_tasks(id),
 request_id TEXT NOT NULL UNIQUE, action TEXT NOT NULL, evidence TEXT NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_unit ON events(unit_id,id);
CREATE INDEX IF NOT EXISTS issues_by_unit ON issues(unit_id,status);
CREATE INDEX IF NOT EXISTS care_events_by_task ON care_events(task_id,id);
CREATE TABLE IF NOT EXISTS product_mappings (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 erp_code TEXT NOT NULL, product_id TEXT NOT NULL, previous_id INTEGER NOT NULL DEFAULT 0,
 source_snapshot TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mappings_by_code ON product_mappings(erp_code,id);
CREATE TABLE IF NOT EXISTS unit_orders (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 unit_id TEXT NOT NULL REFERENCES units(id), erp_order_id INTEGER NOT NULL,
 mapping_id INTEGER NOT NULL REFERENCES product_mappings(id), snapshot TEXT NOT NULL,
 evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_by_unit ON unit_orders(unit_id,id);
CREATE TABLE IF NOT EXISTS material_lots (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 source TEXT NOT NULL, source_id INTEGER NOT NULL, source_snapshot TEXT NOT NULL,
 supplier TEXT NOT NULL, supplier_lot TEXT NOT NULL, unit TEXT NOT NULL,
 expires_on TEXT, received_quantity TEXT, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(source,source_id,supplier,supplier_lot)
);
CREATE TABLE IF NOT EXISTS material_links (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 unit_id TEXT NOT NULL REFERENCES units(id), lot_id INTEGER NOT NULL REFERENCES material_lots(id),
 quantity TEXT NOT NULL, occurred_on TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS material_links_by_unit ON material_links(unit_id,id);
CREATE INDEX IF NOT EXISTS material_links_by_lot ON material_links(lot_id,id);
CREATE TABLE IF NOT EXISTS trace_objects (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
 name TEXT NOT NULL, part_no TEXT NOT NULL, version_label TEXT NOT NULL, lot TEXT NOT NULL,
 evidence TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assembly_links (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 parent_kind TEXT NOT NULL, parent_id TEXT NOT NULL, child_kind TEXT NOT NULL, child_id TEXT NOT NULL,
 occurred_at TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assembly_removals (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 link_id INTEGER NOT NULL UNIQUE REFERENCES assembly_links(id), occurred_at TEXT NOT NULL,
 evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS assembly_by_parent ON assembly_links(parent_kind,parent_id,id);
CREATE INDEX IF NOT EXISTS assembly_by_child ON assembly_links(child_kind,child_id,id);
CREATE TABLE IF NOT EXISTS board_material_links (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 board_id TEXT NOT NULL REFERENCES trace_objects(id), lot_id INTEGER NOT NULL REFERENCES material_lots(id),
 quantity TEXT NOT NULL, occurred_on TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS board_materials_by_board ON board_material_links(board_id,id);
CREATE INDEX IF NOT EXISTS board_materials_by_lot ON board_material_links(lot_id,id);
CREATE TABLE IF NOT EXISTS material_holds (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 lot_id INTEGER NOT NULL REFERENCES material_lots(id), title TEXT NOT NULL,
 owner TEXT NOT NULL, initial_owner TEXT NOT NULL, detected_at TEXT NOT NULL, evidence TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'open', revision INTEGER NOT NULL DEFAULT 0,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_hold_per_lot ON material_holds(lot_id) WHERE status!='closed';
CREATE TABLE IF NOT EXISTS material_hold_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 hold_id INTEGER NOT NULL REFERENCES material_holds(id), action TEXT NOT NULL,
 evidence TEXT NOT NULL, report_number TEXT NOT NULL, owner TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS hold_events_by_case ON material_hold_events(hold_id,id);
CREATE TABLE IF NOT EXISTS material_hold_closures (
 hold_id INTEGER PRIMARY KEY REFERENCES material_holds(id),
 objects_snapshot TEXT NOT NULL, captured_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS route_versions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 product_id TEXT NOT NULL, version_label TEXT NOT NULL, previous_id INTEGER REFERENCES route_versions(id),
 status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(product_id,version_label)
);
CREATE TABLE IF NOT EXISTS route_revisions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 version_id INTEGER NOT NULL REFERENCES route_versions(id), content TEXT NOT NULL,
 content_sha256 TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS route_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 version_id INTEGER NOT NULL REFERENCES route_versions(id), action TEXT NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS unit_routes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 unit_id TEXT NOT NULL UNIQUE REFERENCES units(id), version_id INTEGER NOT NULL REFERENCES route_versions(id),
 snapshot TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS route_revisions_by_version ON route_revisions(version_id,id);
CREATE INDEX IF NOT EXISTS route_actions_by_version ON route_actions(version_id,id);
CREATE TABLE IF NOT EXISTS lab_tasks (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 title TEXT NOT NULL, owner TEXT NOT NULL, scope TEXT NOT NULL, product_id TEXT,
 reservation_start TEXT NOT NULL, reservation_end TEXT NOT NULL,
 request_payload TEXT NOT NULL, plan TEXT NOT NULL, plan_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'planned', revision INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lab_samples (
 task_id INTEGER NOT NULL REFERENCES lab_tasks(id), sample_id TEXT NOT NULL,
 unit_id TEXT REFERENCES units(id), snapshot TEXT NOT NULL,
 PRIMARY KEY(task_id,sample_id)
);
CREATE TABLE IF NOT EXISTS lab_results (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 task_id INTEGER NOT NULL REFERENCES lab_tasks(id), sample_id TEXT NOT NULL,
 test_id TEXT NOT NULL, payload TEXT NOT NULL, unit_event_id INTEGER REFERENCES events(id),
 actor TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(task_id,sample_id) REFERENCES lab_samples(task_id,sample_id)
);
CREATE TABLE IF NOT EXISTS lab_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 task_id INTEGER NOT NULL REFERENCES lab_tasks(id), action TEXT NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS lab_reservations ON lab_tasks(status,reservation_start,reservation_end);
CREATE INDEX IF NOT EXISTS lab_results_by_task ON lab_results(task_id,id);
CREATE INDEX IF NOT EXISTS lab_actions_by_task ON lab_actions(task_id,id);
CREATE INDEX IF NOT EXISTS lab_samples_by_unit ON lab_samples(unit_id,task_id);
CREATE TABLE IF NOT EXISTS rework_cases (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 unit_id TEXT NOT NULL REFERENCES units(id), issue_id INTEGER NOT NULL REFERENCES issues(id),
 owner TEXT NOT NULL, request_payload TEXT NOT NULL, plan TEXT NOT NULL, plan_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rework_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 case_id INTEGER NOT NULL REFERENCES rework_cases(id), action TEXT NOT NULL, payload TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rework_records (
 case_id INTEGER NOT NULL REFERENCES rework_cases(id), event_id INTEGER NOT NULL UNIQUE REFERENCES events(id),
 step_id TEXT NOT NULL, request_payload TEXT NOT NULL, PRIMARY KEY(case_id,event_id)
);
CREATE INDEX IF NOT EXISTS rework_cases_by_unit ON rework_cases(unit_id,status,id);
CREATE INDEX IF NOT EXISTS rework_actions_by_case ON rework_actions(case_id,id);
CREATE TABLE IF NOT EXISTS first_article_gates (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 title TEXT NOT NULL, owner TEXT NOT NULL, lab_task_id INTEGER NOT NULL UNIQUE REFERENCES lab_tasks(id),
 request_payload TEXT NOT NULL, plan TEXT NOT NULL, plan_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'planned', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS first_article_members (
 gate_id INTEGER NOT NULL REFERENCES first_article_gates(id), unit_id TEXT NOT NULL REFERENCES units(id),
 PRIMARY KEY(gate_id,unit_id)
);
CREATE TABLE IF NOT EXISTS first_article_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 gate_id INTEGER NOT NULL REFERENCES first_article_gates(id), action TEXT NOT NULL, payload TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS first_article_by_unit ON first_article_members(unit_id,gate_id);
CREATE TABLE IF NOT EXISTS release_dossiers (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 unit_id TEXT NOT NULL REFERENCES units(id), request_payload TEXT NOT NULL,
 snapshot TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL, declarations TEXT NOT NULL,
 authorization_reference TEXT NOT NULL, authorized_on TEXT NOT NULL, evidence TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending_review', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_release ON release_dossiers(unit_id) WHERE status IN ('pending_review','released');
CREATE TABLE IF NOT EXISTS release_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 dossier_id INTEGER NOT NULL REFERENCES release_dossiers(id), action TEXT NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS energy_meters (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 code TEXT NOT NULL UNIQUE, title TEXT NOT NULL, physical_serial TEXT NOT NULL,
 zone_id TEXT NOT NULL, equipment_id TEXT NOT NULL, register_label TEXT NOT NULL,
 multiplier TEXT NOT NULL, max_interval_minutes INTEGER NOT NULL,
 evidence TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS energy_meter_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 meter_id INTEGER NOT NULL REFERENCES energy_meters(id), action TEXT NOT NULL,
 reference TEXT NOT NULL, evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS energy_readings (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 meter_id INTEGER NOT NULL REFERENCES energy_meters(id), counter TEXT NOT NULL,
 occurred_at TEXT NOT NULL, segment_start INTEGER NOT NULL, segment_reason TEXT NOT NULL,
 evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS energy_reading_voids (
 reading_id INTEGER PRIMARY KEY REFERENCES energy_readings(id), request_id TEXT NOT NULL UNIQUE,
 evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS energy_readings_by_meter ON energy_readings(meter_id,occurred_at,id);

CREATE TABLE IF NOT EXISTS tooling_assets (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 code TEXT NOT NULL UNIQUE, physical_serial TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
 kind TEXT NOT NULL, model TEXT NOT NULL, product_id TEXT NOT NULL,
 equipment_ids TEXT NOT NULL, process_ids TEXT NOT NULL, count_definition TEXT NOT NULL,
 life_limit INTEGER NOT NULL, warning_remaining INTEGER NOT NULL, initial_count INTEGER NOT NULL,
 baseline_at TEXT NOT NULL, reference TEXT NOT NULL, evidence TEXT NOT NULL,
 previous_id INTEGER REFERENCES tooling_assets(id), status TEXT NOT NULL DEFAULT 'draft',
 revision INTEGER NOT NULL DEFAULT 0, created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tooling_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 tool_id INTEGER NOT NULL REFERENCES tooling_assets(id), action TEXT NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tooling_usages (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 tool_id INTEGER NOT NULL REFERENCES tooling_assets(id), count INTEGER NOT NULL,
 equipment_id TEXT NOT NULL, process_id TEXT NOT NULL, product_id TEXT NOT NULL,
 occurred_at TEXT NOT NULL, reference TEXT NOT NULL, evidence TEXT NOT NULL,
 source_event_id INTEGER REFERENCES events(id), source_snapshot TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tooling_usage_voids (
 usage_id INTEGER PRIMARY KEY REFERENCES tooling_usages(id), request_id TEXT NOT NULL UNIQUE,
 evidence TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tooling_usages_by_tool ON tooling_usages(tool_id,occurred_at,id);

CREATE TABLE IF NOT EXISTS equipment_signals (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 equipment_id TEXT NOT NULL, origin TEXT NOT NULL, payload TEXT NOT NULL,
 source_sha256 TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS equipment_signal_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 signal_id INTEGER NOT NULL REFERENCES equipment_signals(id), action TEXT NOT NULL,
 reference TEXT NOT NULL, evidence TEXT NOT NULL, original_sha256 TEXT NOT NULL,
 actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS equipment_signals_by_asset ON equipment_signals(equipment_id,origin,id);


CREATE TABLE IF NOT EXISTS delivery_packages (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 request_payload TEXT NOT NULL, title TEXT NOT NULL, recipient_label TEXT NOT NULL,
 document_reference TEXT NOT NULL, public_note TEXT NOT NULL,
 source_snapshot TEXT NOT NULL, preview TEXT NOT NULL, content_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS delivery_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 package_id INTEGER NOT NULL REFERENCES delivery_packages(id), action TEXT NOT NULL,
 payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS delivery_actions_by_package ON delivery_actions(package_id,id);
CREATE UNIQUE INDEX IF NOT EXISTS delivery_document_reference_unique ON delivery_packages(document_reference);

CREATE TABLE IF NOT EXISTS customer_identities (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, company TEXT NOT NULL,
 valid_until TEXT NOT NULL, request_payload TEXT NOT NULL, initial_hash TEXT NOT NULL,
 password_hash TEXT NOT NULL, password_changed_at TEXT, content_sha256 TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customer_identity_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 customer_id INTEGER NOT NULL REFERENCES customer_identities(id),
 action TEXT NOT NULL, payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customer_sessions (
 token_sha256 TEXT PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customer_identities(id),
 csrf_secret TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS customer_login_limits (
 key TEXT PRIMARY KEY, attempts INTEGER NOT NULL, window_start TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customer_publications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, public_id TEXT NOT NULL UNIQUE,
 request_id TEXT NOT NULL UNIQUE, customer_id INTEGER NOT NULL REFERENCES customer_identities(id),
 package_id INTEGER NOT NULL REFERENCES delivery_packages(id), request_payload TEXT NOT NULL,
 identity_sha256 TEXT NOT NULL, package_sha256 TEXT NOT NULL, preview TEXT NOT NULL,
 content_sha256 TEXT NOT NULL, valid_until TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 0,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customer_publication_actions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE,
 publication_id INTEGER NOT NULL REFERENCES customer_publications(id),
 action TEXT NOT NULL, payload TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS customer_publications_by_customer ON customer_publications(customer_id,id);
CREATE INDEX IF NOT EXISTS customer_sessions_by_customer ON customer_sessions(customer_id);
'''


_schema_lock = Lock()
_initialized_files = {}


def initialize(db, path):
    with _schema_lock:
        stat = path.stat()
        identity = (stat.st_dev,stat.st_ino)
        if _initialized_files.get(str(path)) == identity:
            return
        # WAL initialization can race with another worker opening a fresh database.
        for attempt in range(5):
            try:
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript(SCHEMA)
                _initialized_files[str(path)] = identity
                return
            except sqlite3.OperationalError as cause:
                if 'locked' not in str(cause).lower() or attempt == 4:
                    raise
                time.sleep(.05 * (attempt+1))


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connection():
    path = Path(os.environ.get('HM_MANUFACTURING_DB', 'data/manufacturing.db')).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        initialize(db,path)
        with db:
            yield db
    finally:
        db.close()


def audit(db, kind, object_id, action, detail, actor):
    db.execute('INSERT INTO audit(object_type, object_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)',
               (kind, str(object_id), action, json.dumps(detail, ensure_ascii=False), actor, now()))


def unit_detail(db, serial):
    row = db.execute('SELECT * FROM units WHERE id=?', (serial,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    out['events'] = [dict(r) | {'payload': json.loads(r['payload'])} for r in db.execute('SELECT * FROM events WHERE unit_id=? ORDER BY id', (serial,))]
    out['issues'] = [dict(r) for r in db.execute('SELECT * FROM issues WHERE unit_id=? ORDER BY id', (serial,))]
    out['order_links'] = [dict(r) | {'snapshot': json.loads(r['snapshot'])} for r in db.execute('SELECT * FROM unit_orders WHERE unit_id=? ORDER BY id', (serial,))]
    out['material_links'] = [dict(r) | {'source_snapshot': json.loads(r['source_snapshot'])} for r in db.execute('SELECT l.*,m.supplier,m.supplier_lot,m.unit,m.expires_on,m.source_snapshot FROM material_links l JOIN material_lots m ON m.id=l.lot_id WHERE l.unit_id=? ORDER BY l.id', (serial,))]
    from app.manufacturing.quarantine import blockers
    out['material_holds'] = blockers(db).get('unit:'+serial, [])
    from app.manufacturing.routes import unit_route
    out['route'] = unit_route(db, serial)
    out['laboratory_tasks'] = [dict(r) for r in db.execute('SELECT t.id,t.title,t.scope,t.status,s.sample_id FROM lab_samples s JOIN lab_tasks t ON t.id=s.task_id WHERE s.unit_id=? ORDER BY t.id DESC',(serial,))]
    from app.manufacturing.first_article import gates_for_unit
    out['first_article_gates'] = gates_for_unit(db,serial)
    out['rework_cases'] = [dict(r) for r in db.execute('SELECT id,owner,status,plan_sha256 FROM rework_cases WHERE unit_id=? ORDER BY id DESC',(serial,))]
    from app.manufacturing.release import summary
    out['release'] = summary(db,serial)
    return out
