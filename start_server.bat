@echo off
py -m pip install -q numpy
py server.py %*
pause
