"""Manual real-launchd acceptance: disposable label, directory, three random ports."""
import json,os,plistlib,socket,subprocess,sys,tempfile,time,signal
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'scripts'))
import local_services as s
import local_autostart as a

def wait_for(check,seconds=25):
 deadline=time.monotonic()+seconds
 while time.monotonic()<deadline:
  value=check()
  if value:return value
  time.sleep(.2)
 raise AssertionError('Disposable launchd acceptance timed out')

def main():
 assert sys.platform=='darwin'
 with tempfile.TemporaryDirectory(prefix='汇铭-launchd-验收-') as folder:
  root=Path(folder).resolve();runtime=root/'runtime';runtime.mkdir();(root/'index.html').write_text('isolated-huiming-launchd-fixture')
  specs=[]
  for name in ('api','platform','factory'):
   with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
   specs.append(s.Service(name,port,root,(sys.executable,'-m','http.server',str(port),'--bind','127.0.0.1'),'/',(b'isolated-huiming-launchd-fixture',)))
  runner=root/'fixture-watch.py';runner.write_text(f'''import sys
from pathlib import Path
sys.path.insert(0,{str(ROOT/'scripts')!r})
import local_services as s
import local_supervisor as m
m.ROOT=Path({str(root)!r});m.RUNTIME=Path({str(runtime)!r});m.WATCH_COMMAND=(sys.executable,__file__,'watch');m.POLL_INTERVAL=.2
m.Manager=lambda:s.Manager(m.RUNTIME)
m.specifications=lambda:[{','.join('s.Service('+','.join([repr(x.name),str(x.port),'m.ROOT',repr(x.command),repr(x.path),repr(x.markers)])+')' for x in specs)}]
raise SystemExit(m.watch())
''')
  label='com.huiming.manufacturing.verify-'+uuid4().hex;target=f'gui/{os.getuid()}/{label}'
  config=a.configuration();config.update(Label=label,ProgramArguments=[sys.executable,str(runner),'watch'],WorkingDirectory=str(root),ThrottleInterval=2,StandardOutPath=str(root/'launchd.log'),StandardErrorPath=str(root/'launchd.log'))
  plist=root/(label+'.plist');plist.write_bytes(plistlib.dumps(config));plist.chmod(0o600)
  def ctl(*args):return subprocess.run(['/bin/launchctl',*args],text=True,capture_output=True,timeout=10)
  def watcher():
   r=s.read_json(runtime/'supervisor.json');v=s.identity(r.get('pid'))
   return v if v and v==r.get('identity') and str(runner) in v['command'] else None
  def ready():
   v=watcher()
   return v if v and all(s.healthy(x) and s.owned_listener(x,s.read_json(runtime/(x.name+'.json')).get('pid',0)) for x in specs) else None
  manager=s.Manager(runtime)
  def unload():
   r=ctl('bootout',target)
   if r.returncode and 'Could not find service' not in r.stderr:raise AssertionError(r.stderr)
   wait_for(lambda:not watcher())
  try:
   r=ctl('bootstrap',f'gui/{os.getuid()}',str(plist));assert not r.returncode,r.stderr
   first=wait_for(ready)
   # SIGTERM actual children, observe autonomous recovery without manager.tick.
   recovered=[]
   for spec in specs:
    record=s.read_json(runtime/(spec.name+'.json'));old=record['pid'];assert s.identity(old)==record['identity']
    os.kill(old,signal.SIGTERM)
    def changed():
     new=s.read_json(runtime/(spec.name+'.json')).get('pid')
     return new if new!=old and s.healthy(spec) and s.owned_listener(spec,new) else None
    new=wait_for(changed);recovered.append({'service':spec.name,'before':old,'after':new,'recovered':True})
   held={x.name:s.read_json(runtime/(x.name+'.json'))['pid'] for x in specs}
   observed=watcher();assert observed==s.identity(observed['pid']);os.kill(observed['pid'],signal.SIGTERM)
   second=wait_for(lambda:(r if (r:=ready()) and r['pid']!=observed['pid'] else None))
   assert all(s.read_json(runtime/(x.name+'.json'))['pid']==held[x.name] for x in specs)
   unload()
   # Fresh bootstrap is the same launchd load path used at a new login.
   assert not ctl('bootstrap',f'gui/{os.getuid()}',str(plist)).returncode
   third=wait_for(ready);assert third['pid']!=second['pid']
   unload()
   for spec in specs:assert manager.stop(spec)
   wait_for(lambda:all(not s.occupied(x.port) for x in specs))
   time.sleep(3);assert not watcher() and all(not s.occupied(x.port) for x in specs)
   print(json.dumps({'real_launchd':True,'login_load_equivalent':True,'services':recovered,'watcher_restarted':True,'healthy_services_preserved_on_watcher_restart':True,'explicit_unload_stops_respawn':True,'job_removed':ctl('print',target).returncode!=0},ensure_ascii=False))
  finally:
   ctl('bootout',target)
   for spec in specs:manager.stop(spec)
if __name__=='__main__':main()
