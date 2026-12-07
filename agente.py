# agentes tabulares: iteración de valores (bellman) y q-learning (tabla q)
import random

import numpy as np

from laberinto import ACCIONES

# más estados que esto no caben en memoria para la iteración de valores
MAXIMO_ESTADOS_BELLMAN = 30_000_000


class _Agente:
    # política tabular: una fila por estado, indexada en orden fila mayor
    def __init__(self, dimensiones):
        self.dimensiones = tuple(dimensiones)
        self.total_estados = int(np.prod(self.dimensiones))

    def _indice(self, estado):
        indice = 0
        for valor, tamano in zip(estado, self.dimensiones):
            indice = indice * tamano + valor
        return indice


def _evaluar(entorno, agente):
    # recorre la política greedy (ε = 0, sin aprender) y la deja como resultado del agente
    estado = entorno.reiniciar()
    while not entorno.terminado and entorno.pasos < entorno.limite_pasos:
        estado, _, _ = entorno.mover(agente.elegir_accion(estado, explorar=False))
    agente.evaluacion = entorno.resultado, entorno.pasos, entorno.puntuacion
    entorno.reiniciar()
    return agente


# ---------- tabla q ----------

class AgenteQ(_Agente):
    metodo = "tabla_q"

    def __init__(self, dimensiones, alfa, gamma, epsilon):
        super().__init__(dimensiones)
        # un valor por (estado, acción), todos en cero al empezar
        self.tabla_q = np.zeros((self.total_estados, len(ACCIONES)))
        self.alfa, self.gamma, self.epsilon = alfa, gamma, epsilon

    @property
    def estados_visitados(self):
        return int(np.count_nonzero(self.tabla_q.any(axis=1)))

    def elegir_accion(self, estado, explorar=True):
        # ε-greedy: al azar con probabilidad ε; si no, la de mayor q (empates al azar)
        if explorar and random.random() < self.epsilon:
            return random.randrange(len(ACCIONES))
        valores = self.tabla_q[self._indice(estado)]
        return random.choice(np.flatnonzero(valores == valores.max()).tolist())

    def aprender(self, estado, accion, recompensa, siguiente, terminado):
        # q(s,a) ← q(s,a) + α [r + γ maxₐ' q(s',a') − q(s,a)], sin futuro si s' es terminal
        futuro = 0.0 if terminado else self.tabla_q[self._indice(siguiente)].max()
        fila = self.tabla_q[self._indice(estado)]
        fila[accion] += self.alfa * (recompensa + self.gamma * futuro - fila[accion])


def entrenar_tabla_q(entorno, episodios=5000, alfa=.5, gamma=.99, epsilon=1.0,
                     epsilon_minimo=0.0, informar_progreso=None):
    # tabla nueva en cero para este entorno; se conserva entre episodios
    agente = AgenteQ(entorno.dimensiones, alfa, gamma, epsilon)
    # ε baja en línea recta hasta ε mínimo a mitad del entrenamiento
    tramo = max(1, episodios // 2)
    sin_avance = 2 * entorno.filas * entorno.columnas
    exitos = 0
    for episodio in range(episodios):
        agente.epsilon = max(epsilon_minimo,
                             epsilon - (epsilon - epsilon_minimo) * episodio / tramo)
        # cada episodio reinicia el entorno
        estado = entorno.reiniciar()
        ultimo_avance = 0
        while not entorno.terminado and entorno.pasos < entorno.limite_pasos:
            accion = agente.elegir_accion(estado)
            siguiente, recompensa, terminado = entorno.mover(accion)
            # solo se actualiza la entrada (estado, acción) recién usada
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            if siguiente[0] != estado[0]:
                ultimo_avance = entorno.pasos
            estado = siguiente
            # se corta el episodio si da vueltas sin avanzar (p. ej. junto a una recarga)
            if entorno.pasos - ultimo_avance > sin_avance:
                break
        exitos += entorno.resultado == "salida"
        if informar_progreso and episodio % max(1, episodios // 100) == 0:
            informar_progreso(episodio * 95 // episodios)
    # para visualizar: ε = 0 y sin actualizar q
    agente.epsilon = 0.0
    agente.episodios_exitosos = exitos
    return _evaluar(entorno, agente)


# ---------- ecuación de bellman ----------

class AgenteBellman(_Agente):
    metodo = "bellman"

    def __init__(self, dimensiones, politica, barridos):
        super().__init__(dimensiones)
        self.politica, self.barridos = politica, barridos

    def elegir_accion(self, estado, explorar=False):
        return int(self.politica[self._indice(estado)])


class _Modelo:
    # reglas de Laberinto.mover vectorizadas con numpy para una capa de tesoros completa

    def __init__(self, lab):
        self.lab, self.dimensiones = lab, lab.dimensiones
        celda = lab.celda
        # destino[p, a]: casilla tras la acción (la misma si choca)
        self.destino = np.array(
            [[celda((f + df, c + dc)) if lab.transitable((f, c), (f + df, c + dc))
              else celda((f, c)) for df, dc in ACCIONES] for f, c in lab.casillas])
        total = len(lab.casillas)
        self.lodo = np.isin(np.arange(total), [celda(c) for c in lab.lodo])
        self.bit_tesoro = np.full(total, -1)
        for indice, tesoro in enumerate(lab.tesoros):
            self.bit_tesoro[celda(tesoro)] = indice
        self.salida = celda(lab.salida)
        self.ruta = np.array([celda(c) for c in lab.ruta_enemigo], dtype=int)

    def capa(self, mascara):
        # transiciones de todos los estados con estos tesoros: (siguiente, recompensa, terminal)
        lab, r = self.lab, self.lab.recompensas
        resto = self.dimensiones[1:]
        ejes = np.indices(resto).reshape(len(resto), -1)
        posicion = ejes[0][:, None]
        nueva = self.destino[ejes[0]]
        bloqueado = nueva == posicion
        bit = np.maximum(self.bit_tesoro[nueva], 0)
        nuevo = ~bloqueado & (self.bit_tesoro[nueva] >= 0) & (((mascara >> bit) & 1) == 0)
        todos = mascara == (1 << len(lab.tesoros)) - 1
        meta = (~bloqueado & ~nuevo & (nueva == self.salida)
                & (todos or not lab.tesoro_obligatorio))
        recompensa = np.select([bloqueado, nuevo, meta, self.lodo[nueva]],
                               [r["obstaculo"], r["tesoro"], r["salida"], r["lodo"]],
                               r["paso"]).astype(float)
        terminal = meta
        componentes = [np.where(nuevo, mascara | (1 << bit), mascara), nueva]
        if len(self.ruta):
            # mismo criterio que laberinto.choca, para todas las fases a la vez
            fase = ejes[1][:, None]
            fase_nueva = (fase + 1) % len(self.ruta)
            choque = ((nueva == self.ruta[fase_nueva])
                      | ((nueva == self.ruta[fase]) & (posicion == self.ruta[fase_nueva])))
            recompensa += choque * r["enemigo"]
            terminal = terminal | choque
            componentes.append(np.broadcast_to(fase_nueva, nueva.shape))
        siguiente = np.ravel_multi_index(componentes, self.dimensiones)
        return siguiente, recompensa, terminal


def entrenar_bellman(laberinto, gamma=.99, tolerancia=1e-4, maximo_barridos=20_000,
                     informar_progreso=None):
    # iteración de valores: v(s) ← maxₐ [r(s,a) + γ v(s')], con v(terminal) = 0
    modelo = _Modelo(laberinto)
    capas = modelo.dimensiones[0]
    tamano = int(np.prod(modelo.dimensiones[1:]))
    if capas * tamano > MAXIMO_ESTADOS_BELLMAN:
        raise ValueError(
            f"{capas * tamano:,} estados: demasiados para la iteración de valores. "
            "Reduce el tablero, los tesoros o la patrulla del enemigo.")
    valores = np.zeros(capas * tamano)
    politica = np.zeros(capas * tamano, dtype=np.int8)
    barridos = 0
    # los tesoros nunca se pierden: se resuelve desde la última capa, cuyos sucesores
    # ya son definitivos
    for numero, mascara in enumerate(range(capas - 1, -1, -1)):
        capa = slice(mascara * tamano, (mascara + 1) * tamano)
        siguiente, recompensa, terminal = modelo.capa(mascara)
        for _ in range(maximo_barridos):
            barridos += 1
            q = recompensa + gamma * np.where(terminal, 0.0, valores[siguiente])
            nuevos = q.max(axis=1)
            cambio = np.abs(nuevos - valores[capa]).max()
            valores[capa] = nuevos
            if cambio < tolerancia:
                break
        politica[capa] = q.argmax(axis=1)
        if informar_progreso:
            informar_progreso((numero + 1) * 95 // capas)
    return _evaluar(laberinto, AgenteBellman(modelo.dimensiones, politica, barridos))
