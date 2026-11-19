"""Lectura de cuadrículas ASCII y asignación interactiva de símbolos."""
import json
from pathlib import Path
import re
import subprocess
import sys

TIPOS = ("inicio", "fin", "obstaculo", "lodo", "tesoro", "libre")
PREDETERMINADOS = {
    "A": "inicio", "I": "inicio", "S": "inicio",
    "B": "fin", "F": "fin", "E": "fin",
    "#": "obstaculo", "X": "obstaculo",
    "T": "lodo", "L": "lodo", "$": "tesoro", "*": "tesoro",
    ".": "libre", "0": "libre", "_": "libre",
}


def _tokenizar(linea):
    linea = linea.strip()
    if not linea:
        return None
    if "," in linea or ";" in linea:
        tokens = [token.strip() for token in re.split(r"[,;]", linea)]
    elif len(linea.split()) > 1:
        tokens = linea.split()
    else:
        tokens = list(linea)
    return tokens if len(tokens) >= 2 and all(len(token) == 1 for token in tokens) else None


def extraer_cuadricula(texto):
    """Encuentra el bloque rectangular más grande de símbolos en un texto."""
    grupos, actual, ancho = [], [], None
    for linea in texto.splitlines() + [""]:
        tokens = _tokenizar(linea)
        if tokens and (ancho is None or len(tokens) == ancho):
            actual.append(tokens)
            ancho = len(tokens)
        else:
            if len(actual) >= 2:
                grupos.append(actual)
            actual = [tokens] if tokens else []
            ancho = len(tokens) if tokens else None
    if not grupos:
        raise ValueError("No se encontró una cuadrícula rectangular en el archivo.")
    cuadricula = max(grupos, key=lambda grupo: len(grupo) * len(grupo[0]))
    if len(cuadricula) > 20 or len(cuadricula[0]) > 20:
        raise ValueError("La cuadrícula no puede superar 20×20.")
    return cuadricula


def leer_cuadricula(ruta):
    extension = Path(ruta).suffix.lower()
    if extension not in (".txt", ".csv"):
        raise ValueError(
            "Guarda la cuadrícula de la imagen como texto (.txt o .csv); "
            "las capturas no se importan porque el OCR puede alterar las celdas.")
    texto = Path(ruta).read_text(encoding="utf-8-sig")
    return extraer_cuadricula(texto)


def seleccionar_y_configurar():
    """Ejecuta los diálogos fuera del proceso de SDL para evitar conflictos."""
    proceso = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--dialogo"],
        capture_output=True, text=True)
    if proceso.returncode != 0:
        detalle = proceso.stderr.strip().splitlines()[-1] if proceso.stderr.strip() else ""
        raise RuntimeError(f"El selector de archivos falló. {detalle}".strip())
    try:
        resultado = json.loads(proceso.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("El selector devolvió una respuesta no válida.") from error
    if resultado is None:
        return None
    if "error" in resultado:
        raise ValueError(resultado["error"])
    return resultado["ruta"], resultado["cuadricula"], resultado["mapeo"]


def _seleccionar_y_configurar_tk():
    """Diálogo ejecutado únicamente por el proceso auxiliar."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog

    raiz = tk.Tk()
    raiz.withdraw()
    raiz.attributes("-topmost", True)
    try:
        ruta = filedialog.askopenfilename(
            parent=raiz, title="Cargar laberinto",
            filetypes=(("Cuadrículas de texto", "*.txt *.csv"),
                       ("Todos los archivos", "*.*")))
        if not ruta:
            return None
        cuadricula = leer_cuadricula(ruta)
        simbolos = sorted({simbolo for fila in cuadricula for simbolo in fila})
        mapeo = {}
        opciones = ", ".join(TIPOS)
        for simbolo in simbolos:
            sugerencia = PREDETERMINADOS.get(simbolo, "libre")
            while True:
                significado = simpledialog.askstring(
                    "Configurar símbolos",
                    f"¿Qué significa '{simbolo}'?\nOpciones: {opciones}",
                    initialvalue=sugerencia, parent=raiz)
                if significado is None:
                    return None
                significado = significado.strip().lower().replace("á", "a")
                if significado in TIPOS:
                    mapeo[simbolo] = significado
                    break
                messagebox.showerror(
                    "Significado no válido",
                    f"Escribe una de estas opciones: {opciones}.", parent=raiz)
        return ruta, cuadricula, mapeo
    finally:
        raiz.destroy()


def _ejecutar_dialogo():
    try:
        resultado = _seleccionar_y_configurar_tk()
        if resultado is None:
            print("null")
            return
        ruta, cuadricula, mapeo = resultado
        print(json.dumps({"ruta": ruta, "cuadricula": cuadricula,
                          "mapeo": mapeo}, ensure_ascii=False))
    except (OSError, UnicodeError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))


if __name__ == "__main__" and "--dialogo" in sys.argv:
    _ejecutar_dialogo()
