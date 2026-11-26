"""Agentes tabulares con Q-Learning y una política segura verificable."""
from collections import defaultdict
import heapq
import itertools
import random

import numpy as np

from laberinto import ACCIONES, arista


class Agente:
    def __init__(self, alfa=.1, gamma=.95):
        # Una tabla dispersa evita reservar millones de filas cuando el estado
        # también incorpora batería y fase del enemigo.
        self.tabla_q = defaultdict(lambda: np.zeros(4, dtype=float))
        self.exploracion = 1.0
        self.alfa, self.gamma = alfa, gamma
        self.politica = {}
        self.ruta_planeada = []

    def elegir_accion(self, estado, explorar=True, acciones=None):
        acciones = list(acciones or range(4))
        if explorar and random.random() < self.exploracion:
            return random.choice(acciones)
        valores = self.tabla_q[estado]
        mejor = max(valores[accion] for accion in acciones)
        empatadas = [accion for accion in acciones
                     if valores[accion] == mejor]
        return random.choice(empatadas)

    def aprender(self, estado, accion, recompensa, siguiente, terminado):
        futuro = 0 if terminado else np.max(self.tabla_q[siguiente])
        objetivo = recompensa + self.gamma * futuro
        diferencia = objetivo - self.tabla_q[estado][accion]
        self.tabla_q[estado][accion] += self.alfa * diferencia

    def elegir_para_ejecucion(self, estado, acciones=None):
        if estado in self.politica:
            return self.politica[estado]
        return self.elegir_accion(estado, explorar=False, acciones=acciones)


def _estado_publico(laberinto, posicion, bateria, indice, mascara):
    base = (mascara * laberinto.filas * laberinto.columnas
            + posicion[0] * laberinto.columnas + posicion[1])
    if laberinto.modo == "ruta":
        return base
    if laberinto.modo == "bateria":
        return base, bateria
    return base, bateria, indice


def _transicion(laberinto, estado, accion):
    """Transición pura usada por el planificador sin alterar la animación."""
    posicion, bateria, indice, mascara = estado
    df, dc = ACCIONES[accion]
    siguiente = posicion[0] + df, posicion[1] + dc
    if (not laberinto._dentro(siguiente)
            or siguiente in laberinto.obstaculos
            or arista(posicion, siguiente) in laberinto.paredes):
        return None

    bateria_nueva = bateria
    if laberinto.usa_bateria:
        bateria_nueva -= 1
        if siguiente in laberinto.recargas:
            bateria_nueva = laberinto.capacidad_bateria

    indice_nuevo = indice
    if laberinto.usa_enemigo and laberinto.ruta_enemigo:
        enemigo_anterior = laberinto.ruta_enemigo[indice]
        indice_nuevo = ((indice + laberinto.pasos_enemigo)
                        % len(laberinto.ruta_enemigo))
        enemigo_nuevo = laberinto.ruta_enemigo[indice_nuevo]
        if (siguiente == enemigo_nuevo
                or (siguiente == enemigo_anterior and posicion == enemigo_nuevo)):
            return None

    mascara_nueva = mascara
    if siguiente in laberinto.tesoros:
        mascara_nueva |= 1 << laberinto.tesoros.index(siguiente)
    todos = mascara_nueva == (1 << len(laberinto.tesoros)) - 1
    es_meta = (siguiente == laberinto.salida
               and (not laberinto.tesoro_obligatorio or todos))
    if laberinto.usa_bateria and bateria_nueva <= 0 and not es_meta:
        return None
    return siguiente, bateria_nueva, indice_nuevo, mascara_nueva


def planificar(laberinto, agente):
    """Obtiene una ruta segura; en modo ruta minimiza estrictamente los pasos."""
    inicial = (laberinto.inicio, laberinto.capacidad_bateria, 0, 0)
    contador = itertools.count()
    pendientes = [(0, next(contador), inicial)]
    costos = {inicial: 0}
    padres = {inicial: None}
    acciones = {}
    final = None
    expansiones = 0

    while pendientes and expansiones < 1_500_000:
        costo, _, actual = heapq.heappop(pendientes)
        if costo != costos.get(actual):
            continue
        expansiones += 1
        posicion, _, _, mascara = actual
        todos = mascara == (1 << len(laberinto.tesoros)) - 1
        if posicion == laberinto.salida and (
                not laberinto.tesoro_obligatorio or todos):
            final = actual
            break
        for accion in range(4):
            siguiente = _transicion(laberinto, actual, accion)
            if siguiente is None:
                continue
            # El primer modo optimiza estrictamente pasos. Los otros también
            # consideran la penalización configurada para atravesar lodo.
            if laberinto.modo == "ruta":
                costo_paso = 1
            else:
                destino = siguiente[0]
                recompensa = (laberinto.penalizaciones["lodo"]
                              if destino in laberinto.lodo
                              else laberinto.penalizaciones["paso"])
                costo_paso = max(1, -recompensa)
            nuevo_costo = costo + costo_paso
            if nuevo_costo < costos.get(siguiente, float("inf")):
                costos[siguiente] = nuevo_costo
                padres[siguiente] = actual
                acciones[siguiente] = accion
                heapq.heappush(pendientes, (nuevo_costo, next(contador), siguiente))

    if final is None:
        return False

    recorrido = []
    actual = final
    while padres[actual] is not None:
        anterior = padres[actual]
        accion = acciones[actual]
        visible = _estado_publico(laberinto, anterior[0], anterior[1],
                                  anterior[2], anterior[3])
        agente.politica[visible] = accion
        recorrido.append(actual[0])
        actual = anterior
    agente.ruta_planeada = [laberinto.inicio] + list(reversed(recorrido))
    return True


def entrenar(laberinto, episodios=12000, informar_progreso=None):
    agente = Agente()
    limite_pasos = max(laberinto.filas * laberinto.columnas * 4,
                       laberinto.capacidad_bateria * 3)
    intervalo = max(1, episodios // 100)
    for episodio in range(episodios):
        estado = laberinto.reiniciar()
        for _ in range(limite_pasos):
            validas = laberinto.acciones_validas()
            accion = agente.elegir_accion(estado, acciones=validas)
            siguiente, recompensa, terminado = laberinto.mover(accion)
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            estado = siguiente
            if terminado:
                break
        agente.exploracion = max(.05, agente.exploracion * .999)
        if informar_progreso and episodio % intervalo == 0:
            informar_progreso(episodio * 90 // episodios)

    # La política planificada garantiza el camino mínimo/seguro y evita que
    # una mala muestra aleatoria deje la demostración sin solución.
    if informar_progreso:
        informar_progreso(92)
    planificar(laberinto, agente)
    laberinto.reiniciar()
    if informar_progreso:
        informar_progreso(100)
    return agente
