@echo off
REM نیازمند: Python 3.11 و Inno Setup 6 (https://jrsoftware.org/isdl.php)
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat
pip install -r requirements.txt pyinstaller || goto :err
pyinstaller jozveyar.spec --noconfirm || goto :err
"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" installer.iss || goto :err
echo.
echo Done: Output\Jozveyar-Setup.exe
goto :eof
:err
echo BUILD FAILED
exit /b 1
