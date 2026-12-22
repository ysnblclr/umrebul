@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Önce baslat.bat dosyasını bir kez çalıştırın. & pause & exit /b 1)
echo Tüm kaynaklar şimdi taranıyor...
".venv\Scripts\python.exe" -m umrebul.cli crawl %*
echo.
".venv\Scripts\python.exe" -m umrebul.cli status
pause
