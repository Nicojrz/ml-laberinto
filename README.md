# Maze Q-Learning

Aplicación gráfica en Python que demuestra el aprendizaje por refuerzo con **Q-Learning**. Los agentes aprenden a llegar del inicio a la salida, evitando obstáculos y acumulando recompensas.

## Características

- Generación de laberintos de 2×2 hasta 20×20.
- Configuración de inicio, salida, obstáculos, lodo y tesoros.
- Entrenamiento automático mediante una tabla Q.
- Tres modos: limpieza, batería y batería con enemigo cíclico.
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

1. Elige uno de los tres modos.
2. Ajusta las dimensiones, los elementos y las penalizaciones.
3. Pulsa **Generar**, o carga una cuadrícula mediante **Cargar archivo**.
4. Selecciona **Entrenar** para iniciar las 2,500 partidas de aprendizaje.
5. Cuando termine, pulsa **Ejecutar** y observa el recorrido del agente.

Los obstáculos bloquean el paso, el lodo aplica penalizaciones y los tesoros producen recompensas. El agente recibe una recompensa mayor al alcanzar la salida.

### Modos

- **Limpieza:** visita todas las casillas transitables y sólo entonces termina
  en la salida, procurando reducir los movimientos repetidos.
- **Batería:** incorpora la carga al estado de Bellman. Cada acción consume una
  unidad y pisar el inicio o el fin restaura la capacidad `filas + columnas`.
- **Enemigo:** añade al estado la posición de una patrulla cíclica. El parámetro
  **Longitud bucle** fija cuántas posiciones tiene su recorrido. El enemigo
  avanza una posición del bucle en cada turno.

La tabla Q es dispersa y usa una representación compacta del progreso para que
los estados adicionales no reserven memoria de forma innecesaria. Al terminar
el aprendizaje se verifica una política segura;
esto garantiza que la demostración cubra todas las casillas y evite batería
agotada y colisiones cuando exista una solución.
