@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto python
py -3 scripts\setup_y_extraer.py --limite 20 --informe
goto fin
:python
python -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
if errorlevel 1 goto falta
python scripts\setup_y_extraer.py --limite 20 --informe
goto fin
:falta
echo Instala Python 3.10 o posterior para usar el extractor.
pause
exit /b 1
:fin
set "resultado=%errorlevel%"
pause
exit /b %resultado%
