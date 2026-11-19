"""Entrenamiento del agente mediante Q-Learning."""
import random
import numpy as np

class Agente:
    def __init__(self, cantidad_estados):
        self.tabla_q = np.zeros((cantidad_estados, 4))
        self.exploracion = 1.0

    def elegir_accion(self, estado, explorar=True):
        if explorar and random.random() < self.exploracion:
            return random.randrange(4)
        return int(np.argmax(self.tabla_q[estado]))

    def aprender(self, estado, accion, recompensa, siguiente, terminado):
        objetivo = (recompensa if terminado else
                    recompensa + .95 * np.max(self.tabla_q[siguiente]))
        diferencia = objetivo - self.tabla_q[estado, accion]
        self.tabla_q[estado, accion] += .1 * diferencia


def entrenar(laberinto, episodios=12000, informar_progreso=None):
    agente = Agente(laberinto.cantidad_estados)
    limite_pasos = laberinto.filas * laberinto.columnas * 4
    for episodio in range(episodios):
        estado = laberinto.reiniciar()
        for _ in range(limite_pasos):
            accion = agente.elegir_accion(estado)
            siguiente, recompensa, terminado = laberinto.mover(accion)
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            estado = siguiente
            if terminado:
                break
        agente.exploracion = max(.05, agente.exploracion * .995)
        if informar_progreso and episodio % (episodios // 100) == 0:
            informar_progreso(episodio * 100 // episodios)
    if informar_progreso:
        informar_progreso(100)
    return agente
