@echo off
title CrowdPulse Control-Room Frontend Console
echo ======================================================================
echo   Starting CrowdPulse Next.js Operations Console on http://localhost:3000
echo   Connecting to API at http://localhost:8000
echo ======================================================================

cd /d "%~dp0frontend"
rem Backend runs on port 8000 (start_backend.bat). A frontend/.env.local value wins over this.
if not defined NEXT_PUBLIC_API_URL set NEXT_PUBLIC_API_URL=http://localhost:8000
if exist .next\BUILD_ID (
  npm run start
) else (
  npm run dev
)
pause
