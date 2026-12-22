@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title UmreBul (Docker güncelle)

docker info >nul 2>nul || (
  echo Docker çalışmıyor. Docker Desktop'ı açın ve tekrar deneyin.
  pause
  exit /b 1
)

rem Kod ya da kaynak listesi değiştiyse imajı yeniden derler. Veriler (umrebul-veri birimi) korunur.
echo UmreBul imajı yeniden derleniyor...
docker compose up -d --build || (echo Güncellenemedi. & pause & exit /b 1)

rem Yeni derlemeden geriye kalan eski UmreBul imajını sil (başka projelere dokunmaz).
for /f %%i in ('docker images -q --filter "dangling=true" --filter "label=org.opencontainers.image.title=UmreBul"') do docker rmi %%i >nul 2>nul

echo Güncellendi: http://localhost:8840
pause
endlocal
