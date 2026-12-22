@echo off
chcp 65001 >nul
cd /d "%~dp0"
title UmreBul tarama motoru
if not exist ".venv\Scripts\python.exe" (echo Önce baslat.bat dosyasını bir kez çalıştırın. & pause & exit /b 1)
rem Sunucuyu baslat.bat ile açtıysanız buna gerek yok: motor zaten sunucunun içinde çalışır.
".venv\Scripts\python.exe" -m umrebul.cli worker --interval 300
