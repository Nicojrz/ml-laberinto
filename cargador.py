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
    "T": "lodo", "L": "lodo", "$": "tesoro", "*": "tesoro", "M": "fin",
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


PREDETERMINADOS_PAREDES = dict(PREDETERMINADOS, T="tesoro")


def extraer_con_paredes(texto):
    """Lee mapas dibujados con +---+ y | : devuelve casillas y paredes.

    Cada casilla ocupa 4 caracteres; las líneas de + marcan paredes
    horizontales y los | entre casillas marcan paredes verticales.
    """
    lineas = [linea.rstrip() for linea in texto.splitlines()]
    inicio = next((i for i, linea in enumerate(lineas)
                   if re.fullmatch(r"\+(?:(?:---| {3})\+)+", linea)), None)
    if inicio is None:
        return None
    bloque = []
    for linea in lineas[inicio:]:
        if not linea or linea[0] not in "+|":
            break
        bloque.append(linea)
    if len(bloque) < 5 or len(bloque) % 2 == 0:
        raise ValueError("El dibujo del laberinto está incompleto.")
    columnas = (len(bloque[0]) - 1) // 4
    filas = len(bloque) // 2
    if not 2 <= filas <= 20 or not 2 <= columnas <= 20:
        raise ValueError("El laberinto debe medir entre 2×2 y 20×20.")
    ancho = 4 * columnas + 1
    bloque = [linea.ljust(ancho) for linea in bloque]
    cuadricula, paredes = [], []
    for fila in range(filas):
        linea = bloque[2 * fila + 1]
        renglon = []
        for columna in range(columnas):
            simbolo = linea[4 * columna + 2]
            renglon.append("." if simbolo == " " else simbolo)
            if columna + 1 < columnas and linea[4 * columna + 4] == "|":
                paredes.append([[fila, columna], [fila, columna + 1]])
        cuadricula.append(renglon)
        if fila + 1 < filas:
            debajo = bloque[2 * fila + 2]
            for columna in range(columnas):
                if "-" in debajo[4 * columna + 1:4 * columna + 4]:
                    paredes.append([[fila, columna], [fila + 1, columna]])
    return cuadricula, paredes


# Recompensas por defecto del formato con paredes (una por acción).
RECOMPENSAS_MAPA = {"paso": -1, "lodo": -3, "obstaculo": -5,
                    "tesoro": 10, "salida": 0}
_PATRONES_RECOMPENSA = {
    "paso": r"casilla normal\s*([+-]?\d+)",
    "lodo": r"lodo\s*([+-]?\d+)",
    "obstaculo": r"choque\s*([+-]?\d+)",
    "tesoro": r"tesoro\s*([+-]?\d+)",
    "salida": r"meta con tesoro\s*([+-]?\d+)",
}


def extraer_recompensas(texto):
    """Lee las recompensas descritas en la leyenda del mapa, si existen."""
    recompensas = dict(RECOMPENSAS_MAPA)
    minusculas = texto.lower()
    for clave, patron in _PATRONES_RECOMPENSA.items():
        coincidencia = re.search(patron, minusculas)
        if coincidencia:
            recompensas[clave] = int(coincidencia.group(1))
    return recompensas


def leer_laberinto(ruta):
    """Devuelve (cuadricula, paredes, recompensas).

    En cuadrículas simples paredes es [] y recompensas es None (se usan las
    reglas de limpieza de la app).
    """
    texto = _leer_texto(ruta)
    resultado = extraer_con_paredes(texto)
    if resultado is not None:
        return (*resultado, extraer_recompensas(texto))
    return extraer_cuadricula(texto), [], None


def _leer_texto(ruta):
    extension = Path(ruta).suffix.lower()
    if extension not in (".txt", ".csv"):
        raise ValueError(
            "Guarda la cuadrícula de la imagen como texto (.txt o .csv); "
            "las capturas no se importan porque el OCR puede alterar las celdas.")
    return Path(ruta).read_text(encoding="utf-8-sig")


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
    paredes = [tuple(map(tuple, par)) for par in resultado.get("paredes", [])]
    return (resultado["ruta"], resultado["cuadricula"], resultado["mapeo"],
            paredes, resultado.get("recompensas"))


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
        cuadricula, paredes, recompensas = leer_laberinto(ruta)
        sugeridos = PREDETERMINADOS_PAREDES if paredes else PREDETERMINADOS
        simbolos = sorted({simbolo for fila in cuadricula for simbolo in fila})
        mapeo = {}
        opciones = ", ".join(TIPOS)
        for simbolo in simbolos:
            sugerencia = sugeridos.get(simbolo, "libre")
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
        return ruta, cuadricula, mapeo, paredes, recompensas
    finally:
        raiz.destroy()


def _ejecutar_dialogo():
    try:
        resultado = _seleccionar_y_configurar_tk()
        if resultado is None:
            print("null")
            return
        ruta, cuadricula, mapeo, paredes, recompensas = resultado
        print(json.dumps({"ruta": ruta, "cuadricula": cuadricula,
                          "mapeo": mapeo, "paredes": paredes,
                          "recompensas": recompensas}, ensure_ascii=False))
    except (OSError, UnicodeError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))


if __name__ == "__main__" and "--dialogo" in sys.argv:
    _ejecutar_dialogo()
