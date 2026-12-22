@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo UmreBul konteyneri durduruluyor (veriler korunur)...
docker compose stop
echo Durduruldu. Yeniden başlatmak için docker-baslat.bat ya da Docker Desktop ^> Containers ^> umrebul ^> Start.
pause
