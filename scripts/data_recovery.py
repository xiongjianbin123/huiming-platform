#!/usr/bin/env python3
"""Local backup, verification and isolated restoration. No live-file replacement."""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.manufacturing.recovery import RecoveryError, backup_root, code_identity, make_backup, restore_clone, verify_bundle

def main():
    parser = argparse.ArgumentParser(description='汇铭智造平台：本地数据备份和隔离恢复')
    commands = parser.add_subparsers(dest='command',required=True)
    backup = commands.add_parser('backup'); backup.add_argument('--data-dir',type=Path,default=ROOT/'backend/data'); backup.add_argument('--output',type=Path,default=backup_root()); backup.add_argument('--manufacturing-db',type=Path)
    verify = commands.add_parser('verify'); verify.add_argument('bundle',type=Path)
    restore = commands.add_parser('restore-clone'); restore.add_argument('bundle',type=Path); restore.add_argument('--target',type=Path,required=True)
    args = parser.parse_args()
    try:
        if args.command == 'backup':
            sources = {n:args.data_dir/(n+'.db') for n in ('erp','wms','manufacturing')}
            sources['manufacturing'] = args.manufacturing_db or Path(os.environ.get('HM_MANUFACTURING_DB',str(sources['manufacturing'])))
            if not sources['manufacturing'].is_absolute(): parser.error('HM_MANUFACTURING_DB/--manufacturing-db必须为绝对路径，防止从不同工作目录备份错误库')
            bundle = make_backup(sources,args.output,code_identity(ROOT)); m = verify_bundle(bundle)
            print(json.dumps({'bundle':str(bundle),'id':m['id'],'status':'verified_with_warnings' if m['warnings'] else 'verified','warnings':m['warnings'],'scope':'database_only'},ensure_ascii=False))
        elif args.command == 'verify':
            m = verify_bundle(args.bundle)
            print(json.dumps({'id':m['id'],'status':'verified_with_warnings' if m['warnings'] else 'verified','warnings':m['warnings']},ensure_ascii=False))
        else:
            receipt = restore_clone(args.bundle,args.target)
            print(json.dumps({k:receipt[k] for k in ('bundle_id','target','status','warnings','verified_at','scope')},ensure_ascii=False))
        return 0
    except (RecoveryError,OSError,sqlite3.Error) as cause:
        print('操作失败：'+str(cause),file=sys.stderr)
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
