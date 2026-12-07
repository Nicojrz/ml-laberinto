#!/usr/bin/env bash
# abre la aplicación con un solo comando: ./ejecutar.sh
# la primera vez crea el entorno virtual (.venv) e instala las dependencias;
# si el entorno existe pero está roto (p. ej. su python ya no existe), lo rehace
set -euo pipefail
cd "$(dirname "$0")"

VENV=.venv

elegir_python() {
    # primer intérprete disponible con python 3.10 o superior
    for candidato in python3.13 python3.12 python3.11 python3.10 python3.14 python3 python; do
        if command -v "$candidato" >/dev/null 2>&1 &&
            "$candidato" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
            echo "$candidato"
            return 0
        fi
    done
    return 1
}

if ! "$VENV/bin/python" -c 'import numpy, pygame' >/dev/null 2>&1; then
    if ! "$VENV/bin/python" -c '' >/dev/null 2>&1; then
        python=$(elegir_python) || { echo "Se necesita Python 3.10 o superior." >&2; exit 1; }
        echo "Creando el entorno virtual con ${python}…"
        rm -rf "$VENV"
        "${python}" -m venv "$VENV"
    fi
    echo "Instalando dependencias…"
    "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r requirements.txt
fi

exec "$VENV/bin/python" main.py "$@"
