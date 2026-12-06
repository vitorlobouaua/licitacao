@echo off
REM Gera o LicitacoesLF.exe na pasta dist. Precisa do Python 3.10+ instalado (python.org).
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name LicitacoesLF app.py
echo.
echo Pronto: dist\LicitacoesLF.exe
pause
