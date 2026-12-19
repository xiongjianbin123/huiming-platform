#!/usr/bin/env python3
"""Read-only, sanitized status for the authenticated local operations screen."""
import json,time
import local_supervisor as monitor
import local_autostart as agent

def report():
 state=monitor.status()
 try:
  a=agent.status();auto={'installed':a['installed'],'enabled':a.get('enabled',False),'loaded':a['loaded'],'monitor_ready':a['monitor_ready'],'error':None}
 except (OSError,ValueError,RuntimeError) as error:
  auto={'installed':None,'enabled':None,'loaded':None,'monitor_ready':False,'error':'自启配置或后台任务状态无法核对'}
 services=[]
 for item in state['current_services']:
  verified=item['process_exists'] and item['identity_verified'] and item['owned_listener'] and item['healthy']
  service_state='ready' if verified else 'stopped' if not item['process_exists'] and not item['healthy'] else 'unknown'
  services.append({'name':item['name'],'port':item['port'],'state':service_state})
 return {'observed_at':time.time(),'agent':auto,'monitor_ready':state['monitor_ready'],
         'services':services,'scope':'current_user_login','power_boundary':'Mac关闭或睡眠期间无法提供访问；恢复开机并登录后自动启动。'}
if __name__=='__main__':print(json.dumps(report(),ensure_ascii=False,allow_nan=False))
