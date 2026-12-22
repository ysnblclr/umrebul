@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title UmreBul (Docker)

docker info >nul 2>nul || (
  echo Docker çalışmıyor. Docker Desktop'ı açın, simgesi yeşile dönünce bu dosyayı tekrar çalıştırın.
  pause
  exit /b 1
)

rem İmaj yoksa ilk seferde derlenir; varsa yeniden derlenmez (disk dolmasın). Kod değiştiyse docker-guncelle.bat.
echo UmreBul başlatılıyor...
docker compose up -d || (echo Başlatılamadı. & pause & exit /b 1)

echo.
echo Hazır: http://localhost:8840   yönetim: http://localhost:8840/admin
echo Docker Desktop ^> Containers listesinde "umrebul" olarak görünür; oradan durdurup başlatabilirsiniz.
timeout /t 3 >nul
start "" "http://localhost:8840"
endlocal
