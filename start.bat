@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  py -3.12 -m venv .venv || goto :python
  .venv\Scripts\python -m pip install -r requirements.txt || goto :python
)
rem A .NET folder next to this one is used first, else the one installed in Windows.
set "DOTNET=dotnet"
if exist "%~dp0..\dotnet\dotnet.exe" (
  set "DOTNET_ROOT=%~dp0..\dotnet"
  set "DOTNET=%~dp0..\dotnet\dotnet.exe"
)
set "APP=%~dp0desktop\bin\x64\Release\net10.0-windows10.0.19041.0\win-x64\LuckyAI.exe"
if not exist "%APP%" (
  echo Building the window. This happens only once and takes a few minutes.
  "%DOTNET%" build desktop -c Release -v quiet || goto :dotnet
)
start "" "%APP%"
exit /b 0
:python
echo Setup failed. Python 3.12 is needed: https://www.python.org/downloads/
pause
exit /b 1
:dotnet
echo The window could not be built. The .NET 10 SDK is needed: https://dotnet.microsoft.com/download
pause
exit /b 1
