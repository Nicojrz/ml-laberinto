# Maze Q-Learning

Aplicación gráfica en Python que compara dos agentes de aprendizaje por refuerzo: **iteración de valores (ecuación de Bellman)** y **Q-Learning con tabla Q**. Los agentes aprenden a llegar del inicio a la salida, evitando obstáculos y acumulando recompensas.

## Características

- Generación de laberintos de 2×2 hasta 20×20.
- Configuración de inicio, salida, obstáculos, lodo y tesoros.
- Dos métodos de entrenamiento: Bellman (iteración de valores) y Tabla Q.
- Cuatro modos: limpieza, batería, batería con enemigo cíclico y laberinto
  (tesoro → meta).
- Batería de `filas + columnas` movimientos; inicio y fin son recargas.
- Patrulla del enemigo al azar o trazada a mano como circuito.
- Tesoro obligatorio u opcional en el modo laberinto.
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

1. Elige uno de los cuatro modos: carga sus valores iniciales y genera un
   tablero. Elige el método con el botón **Método**.
2. Ajusta las dimensiones, los elementos y las penalizaciones.
3. Pulsa **Generar**, o carga una cuadrícula mediante **Cargar archivo**.
4. Selecciona **Entrenar**: Bellman resuelve el modelo; la Tabla Q juega
   los episodios configurados.
5. Cuando termine, pulsa **Ejecutar** y observa el recorrido del agente.

Los obstáculos bloquean el paso, el lodo aplica penalizaciones y los tesoros producen recompensas. El agente recibe una recompensa mayor al alcanzar la salida.

### Modos

| Modo | Atajos | Lodo | Tesoros | Episodios (Tabla Q) |
|---|---|---|---|---|
| Limpieza | 80 % | 0 | 0 | 2 500 |
| Batería | 80 % | 0 | 0 | 10 000 |
| Enemigo | 80 % | 0 | 0 | 20 000 |
| Laberinto | 10 % | 20 | 2 | 2 500 |

- **Limpieza:** recorre una lista fija de objetivos (todas las casillas, en
  profundidad desde el inicio) y termina en la salida. El objetivo actual se
  marca en naranja. Alcanzarlo da +10 y cada paso que acerca o aleja de él
  da +1 o −1.
- **Batería:** cada acción consume una unidad y pisar el inicio o el fin
  restaura la capacidad `filas + columnas`. La lista de objetivos incluye
  paradas de recarga, planificadas con una pequeña reserva de batería.
- **Enemigo:** el enemigo recorre una patrulla. Por defecto es al azar
  (**Patrulla azar** fija su largo, de ida y vuelta); con **Trazar circuito**
  se eligen casillas contiguas con clics: hacer clic en la primera cierra el
  circuito, en la última la quita, y **Terminar circuito** deja uno abierto
  (de ida y vuelta). Las paradas de recarga reservan batería para esperar al
  enemigo.
- **Laberinto:** recoger los tesoros y llegar a la meta. El botón
  **Tesoro** alterna entre obligatorio (la meta solo termina con todos) y
  opcional.

### Estado

Ambos métodos usan el mismo estado, con la información necesaria para decidir:
`(avance, posición[, batería][, fase del enemigo])`. El avance es la máscara
de tesoros que se poseen (modo laberinto) o cuántos objetivos de la lista van
cumplidos. Guardar *qué* casillas están limpias necesitaría 2^N estados; con
la lista fija basta con un número.

### Métodos

- **Bellman (iteración de valores):** usa el modelo del entorno y repite
  `V(s) ← maxₐ [r(s,a) + γ V(s')]` hasta converger. Como el avance nunca
  disminuye, se resuelve por capas, de la última a la primera. Sólo usa γ.
- **Tabla Q (Q-Learning):** no conoce el modelo. Tabla Q nueva y en cero
  para cada entorno; política ε-greedy; tras cada acción actualiza sólo
  `Q(s,a) ← Q(s,a) + α [r + γ maxₐ' Q(s',a') − Q(s,a)]` (sin término futuro en
  estados terminales). Los episodios reinician el entorno y conservan la
  tabla; ε baja linealmente hasta ε mínimo a mitad de los episodios.

Ambos se visualizan con ε = 0 y sin actualizar la tabla. Bellman resuelve
cualquier tablero cuyo espacio de estados quepa en memoria (hasta 30 millones
de estados).

### Por qué la Tabla Q necesita ayuda con la batería

La batería forma parte del estado, así que una sola acción al azar lleva al
agente a estados (objetivo, casilla, batería) que nunca vio, con todos sus
valores en cero. Si además la batería está justa, ese desvío la agota antes
de que el agente llegue a la parte que le falta aprender. Las paradas de
recarga en la lista de objetivos, la reserva de batería, la guía de
distancia (±1) y ε = 0 en la segunda mitad del entrenamiento evitan ese
bloqueo.
