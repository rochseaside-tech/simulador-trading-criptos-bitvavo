@echo off
title Pruebas del simulador
pushd "%~dp0.."
chcp 65001 >nul
echo Pasando las pruebas automaticas. Tarda menos de un minuto.
echo.
"python\python.exe" -X utf8 -m unittest discover -s pruebas -v
echo.
pause
