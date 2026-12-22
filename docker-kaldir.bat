@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo Bu işlem UmreBul konteynerini ve imajını Docker'dan kaldırır.
echo Toplanan turlar "umrebul-veri" biriminde kalır; onu da silmek isterseniz soruya E yanıtını verin.
choice /c EH /n /m "Devam edilsin mi? (E/H) "
if errorlevel 2 exit /b 0

docker compose down --rmi all
choice /c EH /n /m "Veriler de silinsin mi? (E/H) "
if errorlevel 2 goto son
docker volume rm umrebul_umrebul-veri
:son
echo Kaldırıldı.
pause
endlocal
