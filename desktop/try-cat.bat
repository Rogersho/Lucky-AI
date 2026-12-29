@echo off
rem Opens the Round 0 test of the floating cat. The normal app is still start.bat.
if exist "%~dp0..\..\dotnet\dotnet.exe" set "DOTNET_ROOT=%~dp0..\..\dotnet"
set "APP=%~dp0bin\x64\Release\net10.0-windows10.0.19041.0\win-x64\LuckyAI.exe"
if not exist "%APP%" (echo Build it first: dotnet build -c Release & pause & exit /b 1)
start "" "%APP%"
