@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title UmreBul

rem 8840 zaten kullanılıyorsa (ör. Docker'daki UmreBul açık) ikinci sunucu açılmaz, tarayıcı açılır
netstat -ano | findstr /r /c:":8840 .*LISTENING" >nul && (
  echo UmreBul zaten açık ^(Docker'da ya da başka bir pencerede^). Tarayıcı açılıyor: http://localhost:8840
  start "" "http://localhost:8840"
  timeout /t 3 >nul
  exit /b 0
)

rem ---------------------------------------------------------------- 1) Python sanal ortami
if exist ".venv\Scripts\python.exe" goto :venv_ok
echo [1/3] Python sanal ortamı kuruluyor...
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python bulunamadı. https://www.python.org adresinden Python 3.11 veya üstünü kurun.
  pause
  exit /b 1
)
%PY% -m venv .venv || (echo Sanal ortam kurulamadı. & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || (echo Paketler kurulamadı. & pause & exit /b 1)
:venv_ok

rem ---------------------------------------------------------------- 2) ilk tarama
if exist "data\umrebul.sqlite3" goto :data_ok
echo [2/3] İlk tarama yapılıyor. Bu birkaç dakika sürer...
".venv\Scripts\python.exe" -m umrebul.cli crawl
:data_ok

rem ---------------------------------------------------------------- 3) sunucu + tarama motoru
echo [3/3] UmreBul açılıyor: http://localhost:8840   (yönetim: http://localhost:8840/admin)
echo Tarama motoru sunucunun içinde çalışır; kapatmak için bu pencerede Ctrl+C.
start "" cmd /c "timeout /t 3 >nul & start http://localhost:8840"
".venv\Scripts\python.exe" -m umrebul.cli serve --port 8840 --scheduler
endlocal
