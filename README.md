# Maze Q-Learning

Aplicación gráfica en Python que demuestra el aprendizaje por refuerzo con **Q-Learning**. Los agentes aprenden a llegar del inicio a la salida, evitando obstáculos y acumulando recompensas.

## Características

- Generación de laberintos de 2×2 hasta 20×20.
- Configuración de inicio, salida, obstáculos, lodo y tesoros.
- Entrenamiento automático mediante una tabla Q.
- Tres modos: ruta mínima, batería y batería con enemigo cíclico.
- Batería de `filas + columnas` movimientos y recargas en las esquinas.
- Velocidad de patrulla del enemigo configurable.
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
4. Selecciona **Entrenar** para iniciar las 12,000 partidas de aprendizaje.
5. Cuando termine, pulsa **Ejecutar** y observa el recorrido del agente.

Los obstáculos bloquean el paso, el lodo aplica penalizaciones y los tesoros producen recompensas. El agente recibe una recompensa mayor al alcanzar la salida.

### Modos

- **Ruta mínima:** encuentra un camino con el menor número de movimientos.
- **Batería:** incorpora la carga al estado de Bellman. Cada acción consume una
  unidad y pisar una esquina restaura la capacidad `filas + columnas`.
- **Enemigo:** añade al estado la posición de una patrulla cíclica. El parámetro
  **Avance enemigo** indica cuántas posiciones recorre la patrulla por turno.

La tabla Q es dispersa para que los estados adicionales no reserven memoria de
forma innecesaria. Al terminar el aprendizaje se verifica una política segura;
esto garantiza que la demostración use la ruta mínima o evite batería agotada y
colisiones cuando exista una solución.
