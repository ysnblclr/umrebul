@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Önce baslat.bat dosyasını bir kez çalıştırın. & pause & exit /b 1)
".venv\Scripts\python.exe" -c "import pytest_cov" 2>nul || ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements-dev.txt
echo === Python testleri (kapsam raporuyla) ===
".venv\Scripts\python.exe" -m pytest -q --cov=umrebul --cov-report=term --cov-report=html:data\kapsam
set "PYRC=%errorlevel%"
echo.
echo === JavaScript testleri ===
where node >nul 2>nul && (node --test "tests/js/*.test.js") || echo Node.js kurulu değil, JavaScript testleri atlandı.
echo.
echo Ayrıntılı kapsam raporu: data\kapsam\index.html
echo Canlı site testleri için: .venv\Scripts\python.exe -m pytest -m network
pause
exit /b %PYRC%
