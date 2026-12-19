#!/bin/zsh
cd "${0:A:h}"
/Library/Frameworks/Python.framework/Versions/3.11/bin/python3 scripts/start_local.py
result=$?
if [ "$result" -eq 0 ]; then
  open 'http://127.0.0.1:5173/'
else
  read 'reply?启动未完成，请查看上方提示，按回车关闭。'
fi
exit "$result"
