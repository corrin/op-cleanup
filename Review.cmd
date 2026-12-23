@echo off
echo Approve the local 1Password request when it appears.
py -3.12 "%~dp0audit.py" fetch passwords dns
if errorlevel 1 (
 echo The review could not finish. Check the message above.
 pause
 exit /b 1
)
start "" "%USERPROFILE%\op-cleanup\review.html"
