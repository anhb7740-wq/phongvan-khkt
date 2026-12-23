@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto fail
.venv\Scripts\python -m pip install -r requirements.txt pyinstaller || goto fail
.venv\Scripts\python -m PyInstaller --noconfirm --windowed --name XuongNhac --collect-all customtkinter --collect-all imageio_ffmpeg app.py || goto fail
echo.
echo Xong! Mo dist\XuongNhac\XuongNhac.exe
pause
exit /b
:fail
echo.
echo Dong goi that bai, xem loi o tren.
pause
