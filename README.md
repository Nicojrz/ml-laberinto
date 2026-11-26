# Maze Q-Learning

Aplicación gráfica en Python que demuestra el aprendizaje por refuerzo con **Q-Learning**. Un agente aprende a recorrer un laberinto, evitando obstáculos y acumulando recompensas.

## Características

- Generación de laberintos de 2×2 hasta 20×20.
- Configuración de inicio, salida, obstáculos, lodo y tesoros.
- Entrenamiento automático mediante una tabla Q.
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

1. Ajusta las dimensiones y los elementos del laberinto.
2. Pulsa **Generar**, o carga una cuadrícula mediante **Cargar archivo**.
3. Selecciona **Entrenar** para iniciar las 12,000 partidas de aprendizaje.
4. Cuando termine, pulsa **Ejecutar** y observa el recorrido del agente.

Los obstáculos bloquean el paso, el lodo aplica penalizaciones y los tesoros producen recompensas. El agente recibe una recompensa mayor al alcanzar la salida.
