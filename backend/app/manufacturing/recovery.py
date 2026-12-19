"""Local SQLite recovery bundles. Never replace a live database or export over HTTP."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

NAMES = ('erp', 'wms', 'manufacturing')
BUNDLE_ID = re.compile(r'^\d{8}T\d{6}Z-[a-f0-9]{12}$')
PROJECT = Path(__file__).resolve().parents[3]

class RecoveryError(Exception):
    pass

def now():
    return datetime.now(timezone.utc).isoformat()

def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

def private_directory(path):
    if path.is_symlink():
        raise RecoveryError('目录不能是符号链接')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)

def write_json(path, value):
    with path.open('x', encoding='utf-8') as stream:
        os.chmod(path, 0o600)
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())

def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise RecoveryError('记录文件不可用或大小异常')
    try:
        return json.loads(path.read_text())
    except (ValueError, OSError) as cause:
        raise RecoveryError('记录文件无法读取') from cause

def open_read(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)

def inventory(path, deadline=None):
    """Physical integrity plus stable hashes of schema and every logical row."""
    with closing(open_read(path)) as db:
        if deadline is not None:
            db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        integrity = [r[0] for r in db.execute('PRAGMA integrity_check')]
        if integrity != ['ok']:
            raise RecoveryError('数据库文件完整性检查失败')
        schema = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY type,name").fetchall()
        tables = {}
        for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            quoted = '"' + name.replace('"', '""') + '"'
            columns = [r[1] for r in db.execute('PRAGMA table_info(' + quoted + ')')]
            order = ','.join('"' + c.replace('"', '""') + '"' for c in columns)
            digest = hashlib.sha256(); count = 0
            for row in db.execute('SELECT * FROM ' + quoted + ' ORDER BY ' + order):
                values = [{'blob':v.hex()} if isinstance(v, bytes) else v for v in row]
                digest.update(json.dumps(values, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode() + b'\n')
                count += 1
            tables[name] = {'rows':count, 'sha256':digest.hexdigest()}
        foreign_keys = [list(r) for r in db.execute('PRAGMA foreign_key_check')]
        # Internal sequences are part of recovery, even though not a business table.
        sequence = db.execute('SELECT name,seq FROM sqlite_sequence ORDER BY name').fetchall() if db.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_sequence'").fetchone() else []
        return {'integrity':'ok', 'schema_sha256':hashlib.sha256(json.dumps(schema, ensure_ascii=False).encode()).hexdigest(), 'tables':tables, 'sequences':sequence, 'foreign_key_violations':foreign_keys}

def code_identity(project):
    try:
        revision = subprocess.check_output(['git','rev-parse','HEAD'], cwd=project, text=True, stderr=subprocess.DEVNULL).strip()
        dirty = subprocess.check_output(['git','status','--porcelain','--untracked-files=no'], cwd=project, text=True).splitlines()
    except (OSError, subprocess.SubprocessError):
        revision = None; dirty = []
    references = {}
    for relative in ('backend/app/manufacturing/catalog.json','backend/app/manufacturing/engineering_evidence.json'):
        path = project/relative
        if path.is_file(): references[relative] = sha(path)
    return {'git_revision':revision, 'tracked_dirty_files':[line[3:] for line in dirty], 'reference_sha256':references, 'code_included':False, 'engineering_originals_included':False}

def make_backup(sources, root, identity=None, timeout=20):
    if set(sources) != set(NAMES):
        raise RecoveryError('备份必须同时指定ERP、WMS和制造三个数据库')
    sources = {name:Path(path) for name,path in sources.items()}
    if any(p.is_symlink() or not p.is_file() for p in sources.values()) or len({p.resolve() for p in sources.values()}) != 3:
        raise RecoveryError('源数据库缺失、重复或为符号链接')
    root = Path(root); private_directory(root)
    bundle_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid4().hex[:12]
    staging = Path(tempfile.mkdtemp(prefix='.pending-', dir=root)); os.chmod(staging, 0o700)
    started = now(); deadline = time.monotonic() + timeout
    try:
        with ExitStack() as stack:
            # All write reservations precede all reads: a common stable interval.
            for name in NAMES:
                path = sources[name]
                lock = sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=min(timeout,5))
                stack.callback(lock.close)
                lock.execute('BEGIN IMMEDIATE')
                stack.callback(lock.rollback)
            locked_at = now(); databases = []
            for name in NAMES:
                if time.monotonic() > deadline: raise RecoveryError('备份超过时间上限，已释放写入锁')
                target = staging/(name + '.db')
                target.touch(mode=0o600, exist_ok=False)
                with closing(open_read(sources[name])) as source, closing(sqlite3.connect(target)) as destination:
                    def progress(_status, _remaining, _total):
                        if time.monotonic() > deadline: raise RecoveryError('备份超过时间上限，已释放写入锁')
                    source.backup(destination, pages=128, progress=progress, sleep=.01)
                    destination.execute('PRAGMA journal_mode=DELETE')
                metadata = inventory(target,deadline)
                # Verify source logical data while reservations still hold.
                if json.loads(json.dumps(metadata)) != json.loads(json.dumps(inventory(sources[name],deadline))):
                    raise RecoveryError('备份内容与锁定的源数据库不一致')
                databases.append({'name':name,'filename':target.name,'bytes':target.stat().st_size,'sha256':sha(target),'snapshot':metadata})
            captured_at = now()
        manifest = {'schema_version':1,'id':bundle_id,'started_at':started,'locked_at':locked_at,'captured_at':captured_at,'created_at':now(),'consistency':'coordinated_write_reservations','databases':databases,'identity':identity or {},'scope':'database_only','warnings':sum(len(d['snapshot']['foreign_key_violations']) for d in databases)}
        write_json(staging/'manifest.json',manifest)
        verify_bundle(staging, expected_id=bundle_id)
        target = root/bundle_id
        staging.rename(target)
        return target
    except Exception:
        shutil.rmtree(staging)
        raise

def verify_bundle(path, expected_id=None):
    path = Path(path)
    if path.is_symlink() or not path.is_dir(): raise RecoveryError('备份目录不可用')
    manifest = read_json(path/'manifest.json')
    if not isinstance(manifest,dict) or manifest.get('schema_version') != 1 or not BUNDLE_ID.fullmatch(str(manifest.get('id',''))):
        raise RecoveryError('备份清单格式错误')
    if manifest['id'] != (expected_id or path.name): raise RecoveryError('备份编号不一致')
    entries = manifest.get('databases')
    if not isinstance(entries,list) or len(entries) != 3 or {d.get('name') for d in entries if isinstance(d,dict)} != set(NAMES):
        raise RecoveryError('备份数据库清单不完整')
    for entry in entries:
        if entry.get('filename') != entry['name']+'.db': raise RecoveryError('数据库文件名不符合固定清单')
        file = path/entry['filename']
        if file.is_symlink() or not file.is_file(): raise RecoveryError('备份数据库不可用')
        if file.stat().st_size != entry.get('bytes') or sha(file) != entry.get('sha256'):
            raise RecoveryError('备份数据库指纹或大小不一致')
        if json.loads(json.dumps(inventory(file))) != entry.get('snapshot'):
            raise RecoveryError('备份数据库内容与清单不一致')
    warnings = sum(len(d['snapshot']['foreign_key_violations']) for d in entries)
    if manifest.get('warnings') != warnings or manifest.get('consistency') != 'coordinated_write_reservations' or manifest.get('scope') != 'database_only':
        raise RecoveryError('备份范围、异常数量或一致性标记错误')
    for key in ('started_at','locked_at','captured_at','created_at'):
        try:
            stamp = datetime.fromisoformat(manifest[key])
            if stamp.tzinfo is None: raise ValueError()
        except (KeyError,ValueError,TypeError) as cause:
            raise RecoveryError('备份时间记录格式错误') from cause
    return manifest

def restore_clone(bundle, target):
    """Restore only to a nonexistent directory. Production replacement is excluded."""
    bundle = Path(bundle); target = Path(target)
    manifest = verify_bundle(bundle)
    if target.exists() or target.is_symlink(): raise RecoveryError('恢复目标已存在，禁止覆盖')
    if target.resolve().is_relative_to(bundle.resolve()) or bundle.resolve().is_relative_to(target.resolve()):
        raise RecoveryError('恢复目录不能与备份目录重叠')
    target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    staging = Path(tempfile.mkdtemp(prefix='.restore-',dir=target.parent)); os.chmod(staging,0o700)
    try:
        for entry in manifest['databases']:
            source = bundle/entry['filename']; destination = staging/entry['filename']
            shutil.copyfile(source,destination); os.chmod(destination,0o600)
            if sha(destination) != entry['sha256'] or json.loads(json.dumps(inventory(destination))) != entry['snapshot']:
                raise RecoveryError('恢复副本与已验证备份不一致')
        # Recheck source after copying, detecting replacement during restore.
        current = verify_bundle(bundle)
        if current != manifest: raise RecoveryError('恢复期间备份清单发生变化')
        receipt = {'schema_version':1,'id':uuid4().hex,'bundle_id':manifest['id'],'manifest_sha256':sha(bundle/'manifest.json'),'verified_at':now(),'target':str(target.resolve()),'status':'verified_with_warnings' if manifest['warnings'] else 'verified','database_sha256':{d['name']:d['sha256'] for d in manifest['databases']},'warnings':manifest['warnings'],'scope':'isolated_database_clone'}
        write_json(staging/'recovery-receipt.json',receipt)
        # No existing target is ever replaced, including an empty directory.
        target.mkdir(mode=0o700,exist_ok=False)
        try:
            for file in sorted(staging.iterdir(), key=lambda p:p.name=='recovery-receipt.json'):
                os.link(file,target/file.name)
                file.unlink()
        except Exception:
            # Only files from this attempt are removed; never an existing target.
            shutil.rmtree(target)
            raise
        staging.rmdir()
        drills = bundle/'drills'; private_directory(drills)
        write_json(drills/(receipt['id']+'.json'),receipt)
        return receipt
    except Exception:
        if staging.exists(): shutil.rmtree(staging)
        raise

def backup_root():
    return Path(os.environ.get('HM_BACKUP_ROOT',str(PROJECT/'.runtime/backups')))

def foreign_key_findings(path, violations):
    findings = []
    with closing(open_read(path)) as db:
        for table,row_id,parent,key_id in violations:
            quoted = '"'+table.replace('"','""')+'"'
            constraints = [r for r in db.execute('PRAGMA foreign_key_list('+quoted+')') if r[0] == key_id]
            findings.append({'table':table,'record_id':row_id,'referenced_table':parent,'columns':[r[3] for r in constraints]})
    return findings

def backup_paths(root=None):
    root = Path(root or backup_root())
    if root.is_symlink(): raise RecoveryError('备份根目录不能是符号链接')
    if not root.exists(): return []
    # The random suffix does not encode order within one second. Read only the
    # bounded manifest metadata for the index; content is verified on its page.
    def order(path):
        try:
            if path.is_symlink() or not path.is_dir(): raise RecoveryError('目录不可核查')
            manifest = read_json(path/'manifest.json')
            if not isinstance(manifest,dict) or manifest.get('id') != path.name: raise RecoveryError('编号不可核查')
            created = datetime.fromisoformat(manifest['created_at'])
            if created.tzinfo is None: raise RecoveryError('时区不可核查')
            return created.astimezone(timezone.utc), path.name
        except (RecoveryError,OSError,ValueError,KeyError,TypeError,OverflowError):
            try: created = datetime.strptime(path.name[:16],'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
            except ValueError: created = datetime.min.replace(tzinfo=timezone.utc)
            return created, path.name
    return sorted((p for p in root.iterdir() if BUNDLE_ID.fullmatch(p.name)), key=order, reverse=True)

def summaries(root=None):
    # Legacy callers retain the original bounded list contract.
    return summarize_paths(backup_paths(root)[:10])

def summary_page(root=None, page=1, page_size=10):
    if isinstance(page, bool) or isinstance(page_size, bool) or not isinstance(page, int) or not isinstance(page_size, int) or page < 1 or not 1 <= page_size <= 25:
        raise RecoveryError('备份目录页码不可核查')
    paths = backup_paths(root)
    selected = paths[(page-1)*page_size:page*page_size]
    backups = summarize_paths(selected)
    latest = (backups[0] if selected and selected[0] == paths[0] else summarize_paths(paths[:1])[0]) if paths else None
    return {'backups':backups, 'total':len(paths), 'page':page, 'page_size':page_size, 'latest_backup':latest}

def summarize_paths(paths):
    result = []
    for path in paths:
        try:
            m = verify_bundle(path)
            drills = []; drill_errors = 0
            directory = path/'drills'
            if directory.exists():
                if directory.is_symlink(): raise RecoveryError('恢复记录目录异常')
                manifest_sha = sha(path/'manifest.json')
                for record in directory.glob('*.json'):
                    try:
                        r = read_json(record)
                        expected_status = 'verified_with_warnings' if m['warnings'] else 'verified'
                        if not isinstance(r,dict) or r.get('schema_version') != 1 or r.get('bundle_id') != m['id'] or r.get('manifest_sha256') != manifest_sha or r.get('database_sha256') != {d['name']:d['sha256'] for d in m['databases']} or r.get('scope') != 'isolated_database_clone' or r.get('status') != expected_status or r.get('warnings') != m['warnings'] or datetime.fromisoformat(r['verified_at']).tzinfo is None:
                            raise RecoveryError('演练凭证不一致')
                        drills.append({'verified_at':r['verified_at'],'status':r['status'],'warnings':r['warnings']})
                    except (RecoveryError,OSError,ValueError,KeyError,TypeError):
                        drill_errors += 1
            result.append({'id':m['id'],'created_at':m['created_at'],'checked_at':now(),'status':'verified_with_warnings' if m['warnings'] else 'verified','warnings':m['warnings'],'bytes':sum(d['bytes'] for d in m['databases']),'consistency':m['consistency'],'code_revision':m.get('identity',{}).get('git_revision'),'dirty_code':bool(m.get('identity',{}).get('tracked_dirty_files')),'databases':[{'name':d['name'],'tables':len(d['snapshot']['tables']),'rows':sum(t['rows'] for t in d['snapshot']['tables'].values()),'foreign_key_violations':len(d['snapshot']['foreign_key_violations']),'foreign_key_findings':foreign_key_findings(path/d['filename'],d['snapshot']['foreign_key_violations']),'integrity':d['snapshot']['integrity']} for d in m['databases']],'drills':sorted(drills,key=lambda d:d['verified_at'],reverse=True)[:20], 'drill_errors':drill_errors})
        except (RecoveryError,OSError,sqlite3.Error,ValueError,KeyError,TypeError):
            result.append({'id':path.name,'status':'invalid','error':'备份校验失败，请由本地维护人员检查；不要用于恢复。'})
    return result
