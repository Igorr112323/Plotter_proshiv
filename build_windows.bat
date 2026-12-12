@echo off
rem ============================================================
rem  PlotterText — сборка Windows EXE (onefile)
rem  Требуется Python 3.11+ с python.org-установкой на PATH.
rem  Запуск: просто двойной клик или из консоли.
rem ============================================================
setlocal

cd /d "%~dp0"

echo === [1/4] Виртуальное окружение...
if not exist .venv (
    py -3.11 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat

echo === [2/4] Зависимости...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller

echo === [3/4] PyInstaller...
python -m PyInstaller --clean --noconfirm PlotterText.spec

echo === [4/4] Готово.
echo.
echo EXE:  dist\PlotterText.exe
echo.
pause
endlocal
