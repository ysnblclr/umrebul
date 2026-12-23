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
set "JSRC=0"
where node >nul 2>nul
if errorlevel 1 (echo Node.js kurulu değil, JavaScript testleri atlandı.) else (for %%f in (tests\js\*.test.js) do node --test "%%f" || set "JSRC=1")
echo.
echo Ayrıntılı kapsam raporu: data\kapsam\index.html
echo Canlı site testleri için: .venv\Scripts\python.exe -m pytest -m network
pause
if not "%PYRC%"=="0" exit /b %PYRC%
exit /b %JSRC%
