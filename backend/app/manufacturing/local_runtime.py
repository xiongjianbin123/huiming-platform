"""Only a fixed local status program; no web-accessible process controls."""
import json,subprocess,sys
from pathlib import Path
from fastapi import HTTPException

def report():
 script=Path(__file__).resolve().parents[3]/'scripts/local_runtime_report.py'
 try:
  result=subprocess.run([sys.executable,str(script)],cwd=script.parents[1],capture_output=True,text=True,timeout=12)
  if result.returncode:raise ValueError('local observation failed')
  value=json.loads(result.stdout)
  if value.get('scope')!='current_user_login' or {v['name'] for v in value['services']}!={'api','platform','factory'}:raise ValueError('local observation scope changed')
  return value
 except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
  raise HTTPException(503,'本机后台运行状态暂时无法核对，旧结果不再作为当前依据')
