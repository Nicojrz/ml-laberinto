# Laberinto y robot limpiador

Aplicación gráfica en Python con dos problemas de aprendizaje por refuerzo,
cada uno resuelto con su propio método:

| Modo | Método | Qué hace el agente |
|---|---|---|
| Laberinto | Bellman (iteración de valores) | Recoge los tesoros y llega a la meta, con o sin un enemigo que patrulla. |
| Robot limpiador | Q-Learning (tabla Q) | Limpia toda la sala sin agotar la batería y termina en la salida. |

## Requisitos

- Python 3.10 o superior.
- Dependencias: `numpy` y `pygame-ce`.

## Instalación y ejecución

En macOS o Linux basta un comando:

```bash
./ejecutar.sh
```

La primera vez crea el entorno virtual `.venv` e instala las dependencias; si
el entorno existe pero está roto (por ejemplo, porque se desinstaló el Python
con el que se creó), lo rehace. Las siguientes veces abre la aplicación
directamente.

A mano (también en Windows, activando con `.venv\Scripts\activate`):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## Uso

1. Elige el modo con los botones de arriba del panel.
2. Ajusta los parámetros y las opciones del modo, y pulsa **Generar**.
3. Pulsa **Entrenar** y, cuando termine, **Ejecutar** para ver el recorrido.

### Laberinto (Bellman)

- Laberinto generado de 2×2 a 20×20 (atajos, lodo y hasta 8 tesoros), o
  cargado desde un archivo `.txt` o `.csv` con **Cargar archivo**.
- **Tesoro: obligatorio / opcional**: con obligatorio la meta solo termina el
  episodio cuando se tienen todos los tesoros.
- **Enemigo: sí / no**: el enemigo recorre de ida y vuelta una ruta generada al
  azar (largo = campo **Patrulla**), dibujada en rojo. Se descartan las rutas
  que impiden alcanzar algún tesoro o la meta.
- **Elegir ruta del enemigo** (con el enemigo activo): el primer clic en el
  tablero fija dónde empieza el enemigo y los siguientes, en casillas contiguas
  sin pared en medio, trazan su ruta. Clic en la última casilla la quita; clic
  en la primera cierra un circuito. **Terminar ruta** deja una ruta de ida y
  vuelta (con una sola casilla el enemigo se queda quieto). No puede pisar el
  inicio, el fin ni obstáculos, y se avisa si la ruta impide ganar.
- Cambiar las penalizaciones o las opciones conserva el mismo tablero y la
  misma ruta del enemigo; cambiar **Patrulla** genera otra ruta al azar.
- Estado: `(tesoros que se poseen, posición[, fase del enemigo])`.
- Iteración de valores: `V(s) ← maxₐ [r(s,a) + γ V(s')]` hasta converger. Como
  los tesoros nunca se pierden, se resuelve por capas, de la última a la
  primera. Solo usa γ.

### Robot limpiador (Tabla Q)

- Sala abierta de **5×5, 7×7 o 9×9** (botón **Tablero**), sin obstáculos ni
  lodo. El inicio y la salida son estaciones de recarga.
- Batería de `filas + columnas` movimientos; cada acción gasta una unidad y
  pisar una recarga la llena. Agotarla termina el episodio con penalización.
- El robot sigue una lista fija de casillas (las más cercanas primero, con
  paradas de recarga intercaladas). Alcanzar la siguiente da +10, cada paso que
  acerca o aleja de ella da +1 o −1, y llegar a la salida con todo limpio +100.
- Estado: `(casillas cumplidas, posición, batería)`.
- Q-Learning: tabla en cero, política ε-greedy y
  `Q(s,a) ← Q(s,a) + α [r + γ maxₐ' Q(s',a') − Q(s,a)]`. ε baja linealmente
  hasta ε mínimo a mitad de los episodios. Al cambiar el tamaño se proponen
  2 000, 4 000 u 8 000 episodios.

Ambos agentes se visualizan con ε = 0 y sin actualizar la tabla.

## Archivos

| Archivo | Contenido |
|---|---|
| `ejecutar.sh` | Prepara el entorno y abre la aplicación. |
| `main.py` | Punto de entrada y bucle de Pygame. |
| `pantalla.py` | Interfaz: modos, parámetros, entrenamiento y dibujo. |
| `laberinto.py` | `Tablero` (base común) y `Laberinto`. |
| `limpiador.py` | `Limpiador` (robot con batería). |
| `agente.py` | Iteración de valores y Q-Learning. |
| `cargador.py` | Lectura de mapas de texto y diálogo de símbolos. |
