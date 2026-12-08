@echo off
rem Daily refresh of the live offers (freehire.me, and France Travail when FT_CLIENT_ID / FT_CLIENT_SECRET are set).
rem Schedule once:  schtasks /Create /SC DAILY /ST 08:00 /TN "TalentMatch offers" /TR "%~f0"
cd /d "%~dp0..\src"
"..\.venv\Scripts\python" -m service.sources refresh >> "..\data\app\refresh_log.txt" 2>&1
