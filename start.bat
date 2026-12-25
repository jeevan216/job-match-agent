@echo off
rem Double-click this file to start Job Match. Close the window to stop it.
cd /d "%~dp0"
title Job Match

if not exist .venv\Scripts\python.exe (
  echo Setting up for the first time. This takes a minute or two.
  py -3.12 -m venv .venv || goto failed
)
.venv\Scripts\python.exe -c "import fastapi, uvicorn, dotenv, pypdf, google.genai" 2>nul
if errorlevel 1 (
  .venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto failed
)

if not exist .env (
  copy .env.example .env >nul
  echo Put your Gemini key after GEMINI_API_KEY= in the window that opens, then save it.
  start "" notepad .env
)

rem Open the page once the server has had time to start.
start "" /b cmd /c "ping -n 5 127.0.0.1 >nul & start http://127.0.0.1:8000"
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo Job Match could not start. The reason is shown above.
echo If it says the address is already in use, the app is already running.
pause
exit /b 1
