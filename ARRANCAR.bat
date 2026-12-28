@echo off
title Simulador de criptos
pushd "%~dp0"
if not exist "programa\arrancar.py" goto falta
set "PY=programa\python\python.exe"
if not exist "%PY%" set "PY=py"
chcp 65001 >nul
"%PY%" -X utf8 "programa\arrancar.py"
if %errorlevel% equ 0 exit /b 0
if %errorlevel% equ 3 exit /b 3
if %errorlevel% equ 9009 goto sinpython
echo.
echo El simulador se ha cerrado por un error. Tus carteras siguen guardadas.
echo Vuelve a abrir ARRANCAR. Si se repite, haz una foto a esta ventana.
echo.
pause
exit /b 1

:falta
echo.
echo  Primero hay que descomprimir la carpeta:
echo.
echo   1. Cierra esta ventana.
echo   2. Haz clic derecho en el archivo Simulador-criptos.zip y elige "Extraer todo".
echo   3. Abre la carpeta nueva y haz doble clic en ARRANCAR.
echo.
pause
exit /b 1

:sinpython
echo.
echo  A esta copia le falta Python. Usa el ZIP completo, que ya lo lleva dentro,
echo  o instala Python gratis desde python.org y vuelve a abrir ARRANCAR.
echo.
pause
exit /b 1
