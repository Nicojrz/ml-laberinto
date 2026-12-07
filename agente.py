# agentes tabulares: iteración de valores (bellman) y q-learning (tabla q)
import random

import numpy as np

from laberinto import ACCIONES

# más estados que esto no caben en memoria para la iteración de valores
MAXIMO_ESTADOS_BELLMAN = 30_000_000


def _indice(estado, dimensiones):
    # convierte la tupla de estado en un número de fila (orden fila mayor)
    indice = 0
    for valor, tamano in zip(estado, dimensiones):
        indice = indice * tamano + valor
    return indice


def limite_pasos(laberinto):
    # pasos máximos de un episodio o de la ejecución visual
    return max(500, 4 * laberinto.filas * laberinto.columnas,
               10 * len(laberinto.objetivos))


def evaluar_politica(laberinto, agente):
    # recorre la política greedy (ε = 0, sin aprender) y resume el resultado
    estado = laberinto.reiniciar()
    while not laberinto.terminado and laberinto.pasos < limite_pasos(laberinto):
        estado, _, _ = laberinto.mover(agente.elegir_accion(estado, explorar=False))
    resultado = laberinto.resultado, laberinto.pasos, laberinto.puntuacion
    laberinto.reiniciar()
    return resultado


# ---------- tabla q ----------

class TablaQ:
    # un valor por (estado, acción), todos en cero al empezar
    MAXIMO_DENSO = 2_000_000

    def __init__(self, dimensiones):
        self.dimensiones = tuple(dimensiones)
        total = int(np.prod(self.dimensiones))
        # matriz completa si cabe; si no, filas creadas (en cero) al aparecer
        self.densa = total <= self.MAXIMO_DENSO
        self.valores = np.zeros((total, len(ACCIONES))) if self.densa else {}
        self.visitados = set()

    def __getitem__(self, estado):
        indice = _indice(estado, self.dimensiones)
        self.visitados.add(indice)
        if self.densa:
            return self.valores[indice]
        if indice not in self.valores:
            self.valores[indice] = np.zeros(len(ACCIONES))
        return self.valores[indice]


class AgenteQ:
    metodo = "tabla_q"

    def __init__(self, dimensiones, alfa, gamma, epsilon):
        self.tabla_q = TablaQ(dimensiones)
        self.alfa, self.gamma, self.epsilon = alfa, gamma, epsilon

    def elegir_accion(self, estado, explorar=True):
        # ε-greedy: al azar con probabilidad ε; si no, la de mayor q (empates al azar)
        if explorar and random.random() < self.epsilon:
            return random.randrange(len(ACCIONES))
        valores = self.tabla_q[estado]
        return random.choice(np.flatnonzero(valores == valores.max()).tolist())

    def aprender(self, estado, accion, recompensa, siguiente, terminado):
        # q(s,a) ← q(s,a) + α [r + γ maxₐ' q(s',a') − q(s,a)], sin futuro si s' es terminal
        futuro = 0.0 if terminado else self.tabla_q[siguiente].max()
        fila = self.tabla_q[estado]
        fila[accion] += self.alfa * (recompensa + self.gamma * futuro - fila[accion])


def entrenar_tabla_q(laberinto, episodios=2500, alfa=.5, gamma=.99, epsilon=1.0,
                     epsilon_minimo=0.0, informar_progreso=None):
    # tabla nueva en cero para este entorno; se conserva entre episodios
    agente = AgenteQ(laberinto.dimensiones, alfa, gamma, epsilon)
    # ε baja en línea recta hasta ε mínimo a mitad del entrenamiento
    tramo = max(1, episodios // 2)
    limite = limite_pasos(laberinto)
    sin_avance = 2 * laberinto.filas * laberinto.columnas
    exitos = 0
    for episodio in range(episodios):
        agente.epsilon = max(epsilon_minimo,
                             epsilon - (epsilon - epsilon_minimo) * episodio / tramo)
        # cada episodio reinicia el entorno
        estado = laberinto.reiniciar()
        ultimo_avance = 0
        while not laberinto.terminado and laberinto.pasos < limite:
            accion = agente.elegir_accion(estado)
            siguiente, recompensa, terminado = laberinto.mover(accion)
            # solo se actualiza la entrada (estado, acción) recién usada
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            if siguiente[0] != estado[0]:
                ultimo_avance = laberinto.pasos
            estado = siguiente
            # se corta el episodio si da vueltas sin avanzar (p. ej. junto a una recarga)
            if laberinto.pasos - ultimo_avance > sin_avance:
                break
        exitos += laberinto.resultado == "salida"
        if informar_progreso and episodio % max(1, episodios // 100) == 0:
            informar_progreso(episodio * 95 // episodios)
    # para visualizar: ε = 0 y sin actualizar q
    agente.epsilon = 0.0
    agente.episodios_exitosos = exitos
    agente.evaluacion = evaluar_politica(laberinto, agente)
    return agente


# ---------- ecuación de bellman ----------

class AgenteBellman:
    metodo = "bellman"

    def __init__(self, dimensiones, politica, iteraciones):
        self.dimensiones = tuple(dimensiones)
        self.politica, self.iteraciones = politica, iteraciones
        self.total_estados = len(politica)

    def elegir_accion(self, estado, explorar=False):
        return int(self.politica[_indice(estado, self.dimensiones)])


class _Modelo:
    # reglas de laberinto.mover vectorizadas con numpy para una capa de avance completa

    def __init__(self, lab):
        self.lab = lab
        self.dimensiones = lab.dimensiones
        celda = lambda casilla: casilla[0] * lab.columnas + casilla[1]
        total = lab.filas * lab.columnas
        posiciones = [(f, c) for f in range(lab.filas) for c in range(lab.columnas)]
        # destino[p, a]: casilla tras la acción (la misma si choca)
        self.destino = np.array(
            [[celda((f + df, c + dc)) if lab.transitable((f, c), (f + df, c + dc))
              else celda((f, c)) for df, dc in ACCIONES] for f, c in posiciones])
        self.lodo = np.isin(np.arange(total), [celda(c) for c in lab.lodo])
        self.recarga = np.isin(np.arange(total), [celda(c) for c in lab.recargas])
        self.bit_tesoro = np.full(total, -1)
        for indice, tesoro in enumerate(lab.tesoros):
            self.bit_tesoro[celda(tesoro)] = indice
        self.salida = celda(lab.salida)
        # objetivo de cada avance k; con todo cumplido el objetivo es la salida
        destinos = list(lab.objetivos) + [lab.salida]
        self.objetivo = np.array([celda(c) for c in destinos])
        if lab.objetivo == "limpieza":
            # distancia[k, p]: pasos desde p hasta el objetivo k (para la guía)
            self.distancia = np.array(
                [[lab.distancias(o).get(p, 0) for p in posiciones] for o in destinos])
        self.ruta = np.array([celda(c) for c in lab.ruta_enemigo], dtype=int)

    def capa(self, avance):
        # transiciones de todos los estados con este avance: (siguiente, recompensa, terminal)
        lab, r = self.lab, self.lab.recompensas
        resto = self.dimensiones[1:]
        ejes = np.indices(resto).reshape(len(resto), -1)
        posicion = ejes[0][:, None]
        nueva = self.destino[ejes[0]]
        bloqueado = nueva == posicion
        recompensa = np.where(bloqueado, r["obstaculo"],
                              np.where(self.lodo[nueva], r["lodo"], r["paso"])).astype(float)
        terminal = np.zeros(nueva.shape, dtype=bool)

        if lab.objetivo == "tesoro":
            bit = np.maximum(self.bit_tesoro[nueva], 0)
            nuevo = ~bloqueado & (self.bit_tesoro[nueva] >= 0) & (((avance >> bit) & 1) == 0)
            avance_nuevo = np.where(nuevo, avance | (1 << bit), avance)
            todos = avance == (1 << len(lab.tesoros)) - 1
            meta = (~bloqueado & ~nuevo & (nueva == self.salida)
                    & (todos or not lab.tesoro_obligatorio))
            recompensa = np.where(nuevo, r["tesoro"],
                                  np.where(meta, r["salida"], recompensa))
            terminal |= meta
        else:
            total = len(lab.objetivos)
            limpia = ~bloqueado & (nueva == self.objetivo[avance]) & (avance < total)
            avance_nuevo = avance + limpia
            premio = r["objetivo"] + r["tesoro"] * (self.bit_tesoro[nueva] >= 0)
            guia = self.distancia[avance][posicion] - self.distancia[avance][nueva]
            recompensa += np.where(limpia, premio, guia)

        componentes = [np.broadcast_to(avance_nuevo, nueva.shape), nueva]
        if lab.usa_bateria:
            bateria = ejes[1][:, None]
            bateria_nueva = np.where(self.recarga[nueva], lab.capacidad_bateria,
                                     bateria - 1)
            componentes.append(np.maximum(bateria_nueva, 0))
        if lab.usa_enemigo:
            fase = ejes[-1][:, None]
            if len(self.ruta):
                fase_nueva = (fase + 1) % len(self.ruta)
                choque = ((nueva == self.ruta[fase_nueva])
                          | ((nueva == self.ruta[fase]) & (posicion == self.ruta[fase_nueva])))
                recompensa += choque * r["enemigo"]
                terminal |= choque
            else:
                fase_nueva = fase
            componentes.append(np.broadcast_to(fase_nueva, nueva.shape))
        if lab.objetivo == "limpieza":
            llega = ~terminal & (nueva == self.salida) & (avance_nuevo == len(lab.objetivos))
            recompensa += llega * r["salida"]
            terminal |= llega
        if lab.usa_bateria:
            agotada = ~terminal & (bateria_nueva <= 0)
            recompensa += agotada * r["bateria"]
            terminal |= agotada
        siguiente = np.ravel_multi_index(componentes, self.dimensiones)
        return siguiente, recompensa, terminal


def entrenar_bellman(laberinto, gamma=.99, tolerancia=1e-4, maximo_barridos=20_000,
                     informar_progreso=None, **_hiperparametros_de_q):
    # iteración de valores: v(s) ← maxₐ [r(s,a) + γ v(s')], con v(terminal) = 0
    modelo = _Modelo(laberinto)
    capas = modelo.dimensiones[0]
    tamano = int(np.prod(modelo.dimensiones[1:]))
    if capas * tamano > MAXIMO_ESTADOS_BELLMAN:
        raise ValueError(
            f"{capas * tamano:,} estados: demasiados para la iteración de valores. "
            "Reduce el tablero, la batería o la patrulla del enemigo.")
    valores = np.zeros(capas * tamano)
    politica = np.zeros(capas * tamano, dtype=np.int8)
    barridos = 0
    # el avance nunca baja: se resuelve desde la última capa, cuyos sucesores ya son definitivos
    for numero, avance in enumerate(range(capas - 1, -1, -1)):
        capa = slice(avance * tamano, (avance + 1) * tamano)
        siguiente, recompensa, terminal = modelo.capa(avance)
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
    agente = AgenteBellman(modelo.dimensiones, politica, barridos)
    agente.evaluacion = evaluar_politica(laberinto, agente)
    return agente
