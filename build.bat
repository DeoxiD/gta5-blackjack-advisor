@echo off
rem Builds BlackjackAdvisor.exe into ..\GTA5BlackJack (next to this folder). Folder version and built in %TEMP%:
rem Norton blocks the single-file exe and writing the exe inside the project folder.
cd /d "%~dp0"
if not exist .build-venv uv venv -q --python 3.10 .build-venv || goto :fail
uv pip install -q --python .build-venv\Scripts\python.exe -r requirements.txt pyinstaller || goto :fail
.build-venv\Scripts\python.exe advisor.py --test || goto :fail
.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --onedir --windowed --name BlackjackAdvisor ^
  --add-data "%~dp0advisor_data.npz;." --add-data "%~dp0report_template.html;." ^
  --distpath "%TEMP%\bja-build\dist" --workpath "%TEMP%\bja-build\work" --specpath "%TEMP%\bja-build" advisor.py || goto :fail
robocopy "%TEMP%\bja-build\dist\BlackjackAdvisor" "%~dp0..\GTA5BlackJack" /E /NFL /NDL /NJH /NJS >nul
"%~dp0..\GTA5BlackJack\BlackjackAdvisor.exe" --test && echo Built and tested: %~dp0..\GTA5BlackJack\BlackjackAdvisor.exe
goto :eof
:fail
echo Build failed.
exit /b 1
