"""App-owned local backup worker. Keeps all bundles; never restores or exports data."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import Event, RLock, Thread
from uuid import uuid4
from app.manufacturing import recovery


def clock():
    return datetime.now(timezone.utc)


def stamp(value):
    parsed=datetime.fromisoformat(value)
    if parsed.tzinfo is None:raise ValueError('timezone required')
    return parsed.astimezone(timezone.utc)


class BackupSchedule:
    def __init__(self,sources,root,*,interval=86400,retry=300,grace=60,poll=30,enabled=True,reason='',time_source=clock,identity=None):
        self.sources={n:Path(p).absolute() for n,p in sources.items()}
        self.root=Path(root);self.interval=interval;self.retry=retry;self.grace=grace;self.poll=poll
        self.enabled=enabled;self.reason=reason;self.time_source=time_source;self.identity=identity or (lambda:recovery.code_identity(recovery.PROJECT))
        self.source_key=hashlib.sha256(json.dumps({n:str(p) for n,p in sorted(self.sources.items())},sort_keys=True).encode()).hexdigest()
        self.stop_event=Event();self.thread=None;self.guard=RLock();self.cache=None
        self.view={'phase':'waiting' if enabled else 'disabled','next_due_at':(self.time_source()+timedelta(seconds=grace)).isoformat() if enabled else None,'last_attempt_at':None,'last_success_at':None,'last_bundle_id':None,'error':None}

    def status(self):
        with self.guard:
            active=bool(self.thread and self.thread.is_alive() and not self.stop_event.is_set())
            return {**self.view,'observed_at':self.time_source().isoformat(),'enabled':self.enabled,'running':active,'interval_seconds':self.interval,'retry_seconds':self.retry,'retention':'keep_all','scope':'database_only','reason':self.reason,'phase':self.view['phase'] if active else 'disabled' if not self.enabled else 'stopped'}

    def publish(self,**fields):
        with self.guard:self.view.update(fields)

    def start(self):
        if not self.enabled or self.thread and self.thread.is_alive():return
        self.thread=Thread(target=self.loop,name='huiming-local-backup',daemon=True);self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=30)

    def loop(self):
        try:
            previous=self.previous(self.time_source())
            if previous:
                if stamp(previous['next_due_at'])<self.time_source():previous['next_due_at']=self.view['next_due_at']
                self.publish(**previous)
        except Exception:pass
        if self.stop_event.wait(self.grace):return
        while not self.stop_event.is_set():
            self.tick()
            if self.stop_event.wait(self.poll):return

    def atomic(self,path,value):
        if path.is_symlink():raise recovery.RecoveryError('调度记录不能是符号链接')
        fd,name=tempfile.mkstemp(prefix='.schedule-',dir=path.parent)
        try:
            with os.fdopen(fd,'w') as stream:
                os.fchmod(stream.fileno(),0o600);json.dump(value,stream,ensure_ascii=False);stream.flush();os.fsync(stream.fileno())
            os.replace(name,path)
        finally:
            if Path(name).exists():Path(name).unlink()

    def bundle_token(self,bundle):
        if bundle.is_symlink() or not bundle.is_dir():raise recovery.RecoveryError('备份目录不可核查')
        files=[bundle/'manifest.json',*(bundle/(n+'.db') for n in recovery.NAMES)]
        if any(p.is_symlink() or not p.is_file() for p in files):raise recovery.RecoveryError('备份文件不可核查')
        return tuple((p.stat().st_ino,p.stat().st_size,p.stat().st_mtime_ns) for p in files)

    def previous(self,current):
        path=self.root/'.schedule-state.json'
        if not path.exists() and not path.is_symlink():return None
        value=recovery.read_json(path)
        if not isinstance(value,dict) or value.get('schema_version')!=1 or value.get('source_key')!=self.source_key:return None
        if value.get('phase') not in ('succeeded','failed'):raise recovery.RecoveryError('调度结果不可核查')
        finished=stamp(value['finished_at']);attempted=stamp(value['last_attempt_at'])
        if not attempted<=finished<=current:raise recovery.RecoveryError('调度结果时序不可核查')
        ident=value.get('last_bundle_id');success=None
        if ident:
            if not recovery.BUNDLE_ID.fullmatch(ident):raise recovery.RecoveryError('备份编号不可核查')
            bundle=self.root/ident
            token=self.bundle_token(bundle)
            if self.cache and self.cache[0]==(ident,token):manifest=self.cache[1]
            else:
                manifest=recovery.verify_bundle(bundle)
                if manifest.get('identity',{}).get('backup_source_key')!=self.source_key:raise recovery.RecoveryError('备份与当前库范围不一致')
                self.cache=((ident,token),manifest)
            success=stamp(manifest['created_at'])
            if success>current:raise recovery.RecoveryError('备份时间不可核查')
        if value['phase']=='succeeded' and not success:raise recovery.RecoveryError('成功调度缺少已验证备份')
        due=(success+timedelta(seconds=self.interval)) if value['phase']=='succeeded' else finished+timedelta(seconds=self.retry)
        return {'phase':'waiting' if value['phase']=='succeeded' else 'failed','next_due_at':due.isoformat(),'last_attempt_at':attempted.isoformat(),'last_success_at':success.isoformat() if success else None,'last_bundle_id':ident,'error':None if value['phase']=='succeeded' else '最近自动备份未完成，将按计划重试。'}

    def tick(self):
        if not self.enabled or self.stop_event.is_set():return
        current=self.time_source()
        with self.guard:due=stamp(self.view['next_due_at'])
        if current<due:
            # Watch the immutable anchor cheaply, so damaged copies do not postpone protection.
            if self.view['phase']!='waiting' or not self.view['last_bundle_id']:return
            try:
                if self.previous(current):return
            except (recovery.RecoveryError,OSError,ValueError,KeyError,TypeError):self.cache=None
            self.publish(next_due_at=current.isoformat())
        fd=None;attempted=None
        try:
            recovery.private_directory(self.root)
            fd=os.open(self.root/'.schedule.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);os.fchmod(fd,0o600)
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                self.publish(phase='waiting',next_due_at=(current+timedelta(seconds=self.poll)).isoformat());return
            if (self.root/'.schedule-state.json').is_symlink():raise recovery.RecoveryError('调度记录不能是符号链接')
            try:previous=self.previous(current)
            except (recovery.RecoveryError,OSError,ValueError,KeyError,TypeError):previous=None
            if previous:
                self.publish(**previous)
                if current<stamp(previous['next_due_at']):return
            attempted=current.isoformat();self.publish(phase='running',last_attempt_at=attempted,error=None)
            identity=self.identity()|{'backup_source_key':self.source_key,'trigger':'automatic_local_schedule'}
            bundle=recovery.make_backup(self.sources,self.root,identity)
            manifest=recovery.verify_bundle(bundle);finished=self.time_source()
            terminal={'schema_version':1,'source_key':self.source_key,'phase':'succeeded','last_attempt_at':attempted,'finished_at':finished.isoformat(),'last_bundle_id':bundle.name}
            self.atomic(self.root/'.schedule-state.json',terminal)
            self.journal(terminal)
            self.cache=((bundle.name,self.bundle_token(bundle)),manifest)
            self.publish(phase='waiting',last_success_at=manifest['created_at'],last_bundle_id=bundle.name,next_due_at=(stamp(manifest['created_at'])+timedelta(seconds=self.interval)).isoformat(),error=None)
        except Exception:
            # Errors never expose source paths, credentials or database values in API/log journals.
            finished=self.time_source();self.publish(phase='failed',next_due_at=(finished+timedelta(seconds=self.retry)).isoformat(),error='自动备份未完成，请检查本地备份目录和数据库；稍后重试。')
            if attempted:
                try:
                    terminal={'schema_version':1,'source_key':self.source_key,'phase':'failed','last_attempt_at':attempted,'finished_at':finished.isoformat(),'last_bundle_id':self.view['last_bundle_id']}
                    self.atomic(self.root/'.schedule-state.json',terminal);self.journal(terminal)
                except Exception:pass
        finally:
            if fd is not None:os.close(fd)

    def journal(self,value):
        root=self.root/'.scheduled-runs';recovery.private_directory(root)
        recovery.write_json(root/(uuid4().hex+'.json'),value)


def configured():
    from app.database import engine
    from app.database_wms import wms_engine
    sources={'erp':Path(engine.url.database).absolute(),'wms':Path(wms_engine.url.database).absolute(),'manufacturing':Path(os.environ.get('HM_MANUFACTURING_DB','data/manufacturing.db')).absolute()}
    formal={n:(recovery.PROJECT/'backend/data'/f'{n}.db').absolute() for n in recovery.NAMES}
    explicit_root=os.environ.get('HM_BACKUP_ROOT')
    enabled=os.environ.get('HM_AUTO_BACKUP_ENABLED','1')=='1'
    reason='' if enabled else '本地自动备份已由运行配置停用。'
    if sources!=formal and not explicit_root:
        enabled=False;reason='当前为独立数据范围，未指定独立备份目录。'
    try:
        interval=int(os.environ.get('HM_AUTO_BACKUP_INTERVAL_SECONDS','86400'))
        if not 300<=interval<=604800:raise ValueError()
    except ValueError:
        interval=86400;enabled=False;reason='自动备份间隔配置不可核查。'
    return BackupSchedule(sources,recovery.backup_root(),interval=interval,enabled=enabled,reason=reason)


@asynccontextmanager
async def lifespan(app):
    worker=configured();app.state.local_backup_schedule=worker;worker.start()
    try:yield
    finally:await asyncio.to_thread(worker.stop)
