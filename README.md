# Maze Q-Learning

Aplicación gráfica en Python que compara dos agentes de aprendizaje por refuerzo: **iteración de valores (ecuación de Bellman)** y **Q-Learning con tabla Q**. Los agentes aprenden a llegar del inicio a la salida, evitando obstáculos y acumulando recompensas.

## Características

- Generación de laberintos de 2×2 hasta 20×20.
- Configuración de inicio, salida, obstáculos, lodo y tesoros.
- Dos métodos de entrenamiento: Bellman (iteración de valores) y Tabla Q.
- Cuatro modos: limpieza, batería, batería con enemigo cíclico y laberinto
  (tesoro → meta).
- Batería de `filas + columnas` movimientos; inicio y fin son recargas.
- Longitud exacta del bucle de patrulla configurable.
- Penalizaciones configurables y visibles durante la simulación.
- Ejecución visual del recorrido y registro de movimientos.
- Importación de cuadrículas desde archivos `.txt` o `.csv`.
- Interfaz gráfica desarrollada con Pygame.

## Requisitos

- Python 3.10 o superior.
- Dependencias: `numpy` y `pygame-ce`.

## Instalación y ejecución

```bash
python3 -m venv .venv
source .venv/bin/activate
```

En Windows, activa el entorno con `.venv\Scripts\activate`. Luego instala
las dependencias e inicia la aplicación:

```bash
pip install -r requirements.txt
python main.py
```

## Uso

1. Elige uno de los cuatro modos y el método (botón **Método**).
2. Ajusta las dimensiones, los elementos y las penalizaciones.
3. Pulsa **Generar**, o carga una cuadrícula mediante **Cargar archivo**.
4. Selecciona **Entrenar**: Bellman resuelve el modelo; la Tabla Q juega
   los episodios configurados.
5. Cuando termine, pulsa **Ejecutar** y observa el recorrido del agente.

Los obstáculos bloquean el paso, el lodo aplica penalizaciones y los tesoros producen recompensas. El agente recibe una recompensa mayor al alcanzar la salida.

### Modos

- **Limpieza:** limpia todas las casillas transitables en un orden fijo
  (recorrido en profundidad desde el inicio; la siguiente casilla se marca en
  el tablero) y sólo entonces termina en la salida. Cada casilla limpiada da
  +10.
- **Batería:** incorpora la carga al estado. Cada acción consume una
  unidad y pisar el inicio o el fin restaura la capacidad `filas + columnas`.
- **Enemigo:** añade al estado la fase de una patrulla cíclica. El parámetro
  **Longitud bucle** fija cuántas posiciones tiene su recorrido. Sólo se
  aceptan patrullas que no dejan casillas imposibles de limpiar.
- **Laberinto:** recoger los tesoros y luego llegar a la meta.

### Estado

Ambos métodos usan el mismo estado, con la información necesaria para decidir:
`(progreso, posición[, batería][, fase del enemigo])`. El progreso es la
máscara de tesoros que se poseen (modo laberinto) o cuántas casillas del orden
de limpieza van limpias. Guardar *qué* casillas están limpias necesitaría 2^N
estados; con el orden fijo basta con un número.

### Métodos

- **Bellman (iteración de valores):** usa el modelo del entorno y repite
  `V(s) ← maxₐ [r(s,a) + γ V(s')]` hasta converger. Como el progreso nunca
  disminuye, se resuelve por capas, de la última a la primera. Sólo usa γ.
- **Tabla Q (Q-Learning):** no conoce el modelo. Tabla Q nueva y en cero
  para cada entorno; política ε-greedy; tras cada acción actualiza sólo
  `Q(s,a) ← Q(s,a) + α [r + γ maxₐ' Q(s',a') − Q(s,a)]` (sin término futuro en
  estados terminales). Los episodios reinician el entorno y conservan la
  tabla; ε baja linealmente hasta ε mínimo al 80 % de los episodios.

Ambos se visualizan con ε = 0 y sin actualizar la tabla. Q-Learning resuelve
los modos laberinto y limpieza; con batería necesita tableros pequeños o
muchos más episodios, porque la exploración al azar rara vez descubre cuándo
volver a recargar. Bellman los resuelve todos mientras el espacio de estados
quepa en memoria (hasta 30 millones de estados).
