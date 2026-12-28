#!/bin/bash
# Arranque para Mac. Está hecho, pero no se ha podido probar en un Mac de verdad.
cd "$(dirname "$0")" || exit 1
for p in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    exec "$p" -X utf8 programa/arrancar.py
  fi
done
echo
echo "Hace falta Python. Descárgalo gratis en https://www.python.org/downloads/ e instálalo."
echo "Después, vuelve a abrir este archivo."
echo
read -r -p "Pulsa Intro para cerrar esta ventana."
