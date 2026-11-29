@echo off
cd /d "%~dp0.."
py server\server.py --host 0.0.0.0 --port 25565 --name "Acrylic LAN"
pause
