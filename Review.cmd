@echo off
echo Approve the local 1Password request when it appears.
"%~dp0.venv\Scripts\python.exe" "%~dp0audit.py" fetch passwords dns
if errorlevel 1 (
 echo The review could not finish. Check the message above.
 pause
 exit /b 1
)
start "" "%~dp0data\review.html"
