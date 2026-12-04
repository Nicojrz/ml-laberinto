"""Dos agentes tabulares sobre el mismo estado del laberinto.

- Bellman: iteración de valores con el modelo conocido del entorno,
  V(s) ← maxₐ [r(s,a) + γ V(s')].
- Tabla Q: Q-Learning sin modelo; aprende solo de la experiencia,
  Q(s,a) ← Q(s,a) + α [r + γ maxₐ' Q(s',a') − Q(s,a)].

El estado (ver Laberinto.estado) es (progreso, posición[, batería][, fase
del enemigo]). El progreso solo crece, así que Bellman se resuelve por capas.
"""
import random

import numpy as np

from laberinto import ACCIONES, arista


METODOS = ("bellman", "tabla_q")
# Más estados que esto no caben en memoria para la iteración de valores.
MAXIMO_ESTADOS_BELLMAN = 30_000_000


def _indice(estado, dimensiones):
    indice = 0
    for valor, tamano in zip(estado, dimensiones):
        indice = indice * tamano + valor
    return indice


def _mejor_accion(valores):
    """Acción de mayor valor; los empates se rompen al azar."""
    mejor = np.max(valores)
    return random.choice(np.flatnonzero(valores == mejor).tolist())


# --------------------------------------------------------------------------
# Tabla Q
# --------------------------------------------------------------------------

class TablaQ:
    """Tabla Q inicializada en cero: un valor por (estado, acción).

    Si el espacio de estados cabe en memoria se reserva completo como matriz
    de NumPy; si no, se crean las filas (también en cero) cuando aparecen.
    """
    MAXIMO_DENSO = 2_000_000

    def __init__(self, dimensiones):
        self.dimensiones = tuple(dimensiones)
        self.total_estados = int(np.prod(self.dimensiones))
        self.densa = self.total_estados <= self.MAXIMO_DENSO
        if self.densa:
            self.valores = np.zeros((self.total_estados, len(ACCIONES)))
        else:
            self.valores = {}
        self.visitados = set()

    def __getitem__(self, estado):
        indice = _indice(estado, self.dimensiones)
        self.visitados.add(indice)
        if self.densa:
            return self.valores[indice]
        fila = self.valores.get(indice)
        if fila is None:
            fila = self.valores[indice] = np.zeros(len(ACCIONES))
        return fila


class AgenteQ:
    metodo = "tabla_q"

    def __init__(self, dimensiones, alfa=.1, gamma=.95, epsilon=1.0):
        self.tabla_q = TablaQ(dimensiones)
        self.alfa, self.gamma, self.exploracion = alfa, gamma, epsilon

    def elegir_accion(self, estado, explorar=True):
        """ε-greedy: al azar con probabilidad ε; si no, la de mayor Q."""
        if explorar and random.random() < self.exploracion:
            return random.randrange(len(ACCIONES))
        return _mejor_accion(self.tabla_q[estado])

    def aprender(self, estado, accion, recompensa, siguiente, terminado):
        """Actualiza únicamente la entrada Q(s, a)."""
        futuro = 0.0 if terminado else np.max(self.tabla_q[siguiente])
        objetivo = recompensa + self.gamma * futuro
        fila = self.tabla_q[estado]
        fila[accion] += self.alfa * (objetivo - fila[accion])


def entrenar_tabla_q(laberinto, episodios=2500, alfa=.1, gamma=.95,
                     epsilon=1.0, epsilon_minimo=.05, informar_progreso=None):
    """Q-Learning tabular por episodios.

    - Tabla Q nueva, en cero, para cada entorno (cada entrenamiento).
    - Política ε-greedy sobre las 4 acciones (chocar también se aprende).
    - Tras cada acción se observa (r, s') y se actualiza solo Q(s, a); sin
      término futuro cuando s' es terminal.
    - Cada episodio reinicia el entorno y conserva la tabla; ε baja de forma
      lineal hasta ε mínimo al 80 % de los episodios.
    """
    agente = AgenteQ(laberinto.dimensiones, alfa, gamma, epsilon)
    limite_pasos = _limite_pasos(laberinto)
    intervalo = max(1, episodios // 100)
    tramo = max(1, int(episodios * .8))
    exitos = 0
    for episodio in range(episodios):
        agente.exploracion = max(
            epsilon_minimo,
            epsilon - (epsilon - epsilon_minimo) * episodio / tramo)
        estado = laberinto.reiniciar()
        for _ in range(limite_pasos):
            accion = agente.elegir_accion(estado)
            siguiente, recompensa, terminado = laberinto.mover(accion)
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            estado = siguiente
            if terminado:
                break
        exitos += laberinto.resultado == "salida"
        if informar_progreso and episodio % intervalo == 0:
            informar_progreso(episodio * 95 // episodios)
    # Visualización: ε = 0 y sin actualizar Q.
    agente.exploracion = 0.0
    agente.episodios_exitosos = exitos
    agente.evaluacion = evaluar_politica(laberinto, agente)
    laberinto.reiniciar()
    if informar_progreso:
        informar_progreso(100)
    return agente


# --------------------------------------------------------------------------
# Ecuación de Bellman (iteración de valores)
# --------------------------------------------------------------------------

class AgenteBellman:
    metodo = "bellman"

    def __init__(self, dimensiones, valores, politica, iteraciones):
        self.dimensiones = tuple(dimensiones)
        self.valores, self.politica = valores, politica
        self.iteraciones = iteraciones

    def elegir_accion(self, estado, explorar=False):
        return int(self.politica[_indice(estado, self.dimensiones)])


class _Modelo:
    """Modelo exacto del entorno (las mismas reglas que Laberinto.mover)
    vectorizado con NumPy para una capa de progreso completa."""

    def __init__(self, laberinto):
        lab = self.laberinto = laberinto
        self.dimensiones = lab.dimensiones
        self.capas = self.dimensiones[0]
        self.tamano_capa = int(np.prod(self.dimensiones[1:]))
        filas, columnas = lab.filas, lab.columnas
        total = filas * columnas
        self.celda = lambda posicion: posicion[0] * columnas + posicion[1]

        self.destino = np.full((total, len(ACCIONES)), -1, dtype=np.int64)
        for f in range(filas):
            for c in range(columnas):
                for accion, (df, dc) in enumerate(ACCIONES):
                    siguiente = f + df, c + dc
                    if (lab._dentro(siguiente)
                            and siguiente not in lab.obstaculos
                            and arista((f, c), siguiente) not in lab.paredes):
                        self.destino[f * columnas + c, accion] = self.celda(
                            siguiente)
        self.lodo = np.zeros(total, dtype=bool)
        self.lodo[[self.celda(c) for c in lab.lodo]] = True
        self.recarga = np.zeros(total, dtype=bool)
        self.recarga[[self.celda(c) for c in lab.recargas]] = True
        self.bit_tesoro = np.full(total, -1, dtype=np.int64)
        for indice, tesoro in enumerate(lab.tesoros):
            self.bit_tesoro[self.celda(tesoro)] = indice
        self.salida = self.celda(lab.salida)
        orden = [self.celda(c) for c in lab.orden_limpieza]
        # objetivo[k] = casilla por limpiar con k limpias (−1: ya no quedan).
        self.objetivo = np.array(orden + [-1], dtype=np.int64)
        self.ruta = np.array([self.celda(c) for c in lab.ruta_enemigo],
                             dtype=np.int64)

    def capa(self, progreso):
        """Transiciones de todos los estados con este progreso.

        Devuelve (siguiente, recompensa, terminal), cada uno de forma
        (estados de la capa, acciones).
        """
        lab, pen = self.laberinto, self.laberinto.penalizaciones
        resto = self.dimensiones[1:]
        ejes = np.indices(resto).reshape(len(resto), -1)
        posicion = ejes[0][:, None]
        bateria = ejes[1][:, None] if lab.usa_bateria else None
        fase = ejes[-1][:, None] if lab.usa_enemigo else None
        g = np.int64(progreso)

        destino = self.destino[posicion[:, 0]]
        bloqueado = destino < 0
        nueva = np.where(bloqueado, posicion, destino)
        paso = np.where(self.lodo[nueva], pen["lodo"], pen["paso"])
        recompensa = np.where(bloqueado, pen["obstaculo"], paso).astype(float)
        terminal = np.zeros(nueva.shape, dtype=bool)

        if lab.objetivo == "tesoro":
            bit = self.bit_tesoro[nueva]
            nuevo_tesoro = (~bloqueado & (bit >= 0)
                            & (((g >> np.maximum(bit, 0)) & 1) == 0))
            progreso_nuevo = np.where(
                nuevo_tesoro, g | (1 << np.maximum(bit, 0)), g)
            completo = (1 << len(lab.tesoros)) - 1
            meta = (~bloqueado & ~nuevo_tesoro & (nueva == self.salida)
                    & (g == completo))
            recompensa = np.where(nuevo_tesoro, pen["tesoro"],
                                  np.where(meta, pen["salida"], recompensa))
            terminal |= meta
        else:
            limpia = ~bloqueado & (nueva == self.objetivo[progreso])
            progreso_nuevo = g + limpia
            tesoro = self.bit_tesoro[nueva] >= 0
            recompensa = recompensa + limpia * (
                pen["limpiar"] + tesoro * pen["tesoro"])

        if lab.usa_bateria:
            bateria_nueva = np.where(self.recarga[nueva],
                                     lab.capacidad_bateria, bateria - 1)
        if lab.usa_enemigo and len(self.ruta):
            fase_nueva = (fase + 1) % len(self.ruta)
            choque = ((nueva == self.ruta[fase_nueva])
                      | ((nueva == self.ruta[fase])
                         & (posicion == self.ruta[fase_nueva])))
            recompensa = recompensa + choque * pen["enemigo"]
            terminal |= choque
        elif lab.usa_enemigo:
            fase_nueva = np.zeros_like(fase)
        if lab.objetivo == "limpieza":
            llega = (~terminal & (nueva == self.salida)
                     & (progreso_nuevo == len(self.objetivo) - 1))
            recompensa = recompensa + llega * pen["salida"]
            terminal |= llega
        if lab.usa_bateria:
            agotada = ~terminal & (bateria_nueva <= 0)
            recompensa = recompensa + agotada * pen["bateria"]
            terminal |= agotada

        componentes = [np.broadcast_to(progreso_nuevo, nueva.shape),
                       nueva]
        if lab.usa_bateria:
            componentes.append(np.maximum(bateria_nueva, 0))
        if lab.usa_enemigo:
            componentes.append(np.broadcast_to(fase_nueva, nueva.shape))
        siguiente = np.ravel_multi_index(componentes, self.dimensiones)
        return siguiente, recompensa, terminal


def entrenar_bellman(laberinto, gamma=.95, tolerancia=1e-4,
                     maximo_iteraciones=20_000, informar_progreso=None,
                     **_ignorados):
    """Iteración de valores: V(s) ← maxₐ [r(s,a) + γ V(s')], V(terminal) = 0.

    El progreso (tesoros o casillas limpias) nunca disminuye, así que se
    resuelve cada capa de progreso desde la última: los estados s' de una
    capa posterior ya tienen su valor definitivo.
    """
    modelo = _Modelo(laberinto)
    total = modelo.capas * modelo.tamano_capa
    if total > MAXIMO_ESTADOS_BELLMAN:
        raise ValueError(
            f"{total:,} estados: demasiados para la iteración de valores. "
            "Reduce el tablero, la batería o el bucle del enemigo.")
    valores = np.zeros(total, dtype=np.float64)
    politica = np.zeros(total, dtype=np.int8)
    iteraciones = 0
    for numero, progreso in enumerate(range(modelo.capas - 1, -1, -1)):
        inicio = progreso * modelo.tamano_capa
        capa = slice(inicio, inicio + modelo.tamano_capa)
        siguiente, recompensa, terminal = modelo.capa(progreso)
        for _ in range(maximo_iteraciones):
            iteraciones += 1
            futuro = np.where(terminal, 0.0, valores[siguiente])
            q = recompensa + gamma * futuro
            nuevos = q.max(axis=1)
            cambio = np.max(np.abs(nuevos - valores[capa]))
            valores[capa] = nuevos
            if cambio < tolerancia:
                break
        politica[capa] = q.argmax(axis=1)
        if informar_progreso:
            informar_progreso((numero + 1) * 95 // modelo.capas)
    agente = AgenteBellman(modelo.dimensiones, valores, politica, iteraciones)
    agente.total_estados = total
    agente.evaluacion = evaluar_politica(laberinto, agente)
    laberinto.reiniciar()
    if informar_progreso:
        informar_progreso(100)
    return agente


# --------------------------------------------------------------------------
# Evaluación
# --------------------------------------------------------------------------

def _limite_pasos(laberinto):
    return max(laberinto.filas * laberinto.columnas * 4,
               laberinto.capacidad_bateria * 3,
               len(laberinto.orden_limpieza) * 6)


def limite_ejecucion(laberinto):
    return max(500, len(laberinto.orden_limpieza) * 10)


def evaluar_politica(laberinto, agente):
    """Recorre la política greedy (ε = 0, sin aprender) y resume el resultado."""
    estado = laberinto.reiniciar()
    limite = limite_ejecucion(laberinto)
    pasos = 0
    while not laberinto.terminado and pasos < limite:
        estado, _, _ = laberinto.mover(
            agente.elegir_accion(estado, explorar=False))
        pasos += 1
    resultado = laberinto.resultado, pasos, laberinto.puntuacion
    laberinto.reiniciar()
    return resultado
