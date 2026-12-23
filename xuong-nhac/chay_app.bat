@echo off
cd /d "%~dp0"
if exist .venv\ok goto run
echo Dang cai dat lan dau, vui long cho...
py -3 -m venv .venv || goto fail
.venv\Scripts\python -m pip install -r requirements.txt || goto fail
echo ok> .venv\ok
:run
start "" .venv\Scripts\pythonw app.py
exit /b
:fail
echo.
echo Loi cai dat. Hay cai Python 3.10 tro len tu python.org roi chay lai.
pause
