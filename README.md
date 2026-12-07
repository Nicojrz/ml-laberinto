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
- El robot sigue una lista de casillas con paradas de recarga intercaladas.
  El **orden se sortea** al generar el tablero: cada casilla siguiente se elige
  al azar entre las pendientes que están a lo sumo a **Azar** pasos más que la
  más cercana (0 = solo se sortean los empates; 20 = orden casi totalmente
  aleatorio). **Generar** o cambiar **Azar** sortea otro orden; cambiar
  penalizaciones o hiperparámetros lo conserva.
- Alcanzar la siguiente casilla da +10, cada paso que acerca o aleja de ella da
  +1 o −1, y llegar a la salida con todo limpio +100.
- Estado: `(casillas cumplidas, posición, batería)`.
- Por qué el orden se sortea por tablero y no en cada episodio: para que el
  robot eligiera el orden por sí mismo, el estado tendría que decir *qué*
  casillas están limpias (2⁸¹ estados en 9×9). Con un orden nuevo en cada
  episodio y estado `(objetivo, posición, batería)`, 5×5 funciona, pero 9×9
  necesita 126 000 estados y, aun con el triple de episodios, el agente termina
  en menos de 3 de cada 4 recorridos. Quitar la batería del estado tampoco
  sirve: el −200 por agotarla se atribuye a la acción equivocada.
- Q-Learning: tabla en cero, política ε-greedy y
  `Q(s,a) ← Q(s,a) + α [r + γ maxₐ' Q(s',a') − Q(s,a)]`. ε baja linealmente
  hasta ε mínimo a mitad de los episodios. Al cambiar el tamaño se proponen
  2 000, 4 000 u 8 000 episodios.

Ambos agentes se visualizan con ε = 0 y sin actualizar la tabla.

### Ver cómo aprende la Tabla Q

En el modo Robot limpiador, **Ver aprendizaje paso a paso** entrena con el
robot a la vista. Cada acción se juega en el tablero y el panel explica el
paso. **Pausar** detiene el aprendizaje para leer, las velocidades ×100 y
×1000 recorren episodios rápido, y **Completar** termina en segundo plano el
resto con la misma tabla.

| Punto del enunciado | Dónde se ve |
|---|---|
| 2. Tabla Q en cero, un valor por estado y acción; el estado guarda lo necesario | Panel: `s = (avance, casilla, batería)` y «Tabla Q: X de N estados con valor»: empieza en 0. En el tablero, ○ marca las filas aún en cero. |
| 3. Política ε-greedy | Panel: la acción elegida dice «al azar (probabilidad ε)» o «de mayor Q (greedy)», junto a `Q(s,·)` antes de actualizar. |
| 4. Actualizar solo la entrada usada; sin valor futuro en estados terminales | Panel: `r`, `max Q(s′,·)` (o «s′ terminal: se omite el valor futuro») y la fórmula `Q(s,a) ← …` con sus números. |
| 5. Episodios: reiniciar el entorno, conservar la tabla, bajar ε | Panel: «Episodio k/N · ε»; el rastro se borra al empezar cada episodio y las flechas se conservan. Gráfica: ε (azul) baja mientras la recompensa (naranja) sube. |
| 6. Experimentar con α, γ, ε; tabla nueva por entorno | Al volver a entrenar, la curva anterior queda en gris con sus α, γ y ε para compararlas. Generar, cambiar el tamaño, el azar o las penalizaciones descarta la tabla. |
| 7. Visualizar con ε = 0 y sin actualizar Q | Al **Ejecutar**, el panel muestra «ε = 0, Q fija» y los `Q(s,·)` del estado actual. |

Las flechas del tablero (botón **Valores Q**) muestran en cada casilla la
acción de mayor Q para el objetivo actual, con la batería que tendría el robot
al llegar (o la más cercana que ya tenga valores), y ese valor máximo.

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
