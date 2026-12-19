#!/bin/zsh
cd "${0:A:h}"
/Library/Frameworks/Python.framework/Versions/3.11/bin/python3 scripts/local_supervisor.py stop
result=$?
read 'reply?按回车关闭。'
exit "$result"
