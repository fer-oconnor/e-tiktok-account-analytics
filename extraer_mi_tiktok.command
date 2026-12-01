#!/bin/bash
cd "$(dirname "$0")" || exit 1
python3 scripts/setup_y_extraer.py --limite 20 --informe
resultado=$?
read -r -p "Pulsa Enter para cerrar..." pausa
exit "$resultado"
