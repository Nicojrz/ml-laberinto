"""Agentes tabulares con Q-Learning y una política segura verificable."""
from collections import defaultdict, deque
import heapq
import random

import numpy as np

from laberinto import ACCIONES, arista


METODOS = ("plan", "tabla_q")


class TablaQ:
    """Tabla Q inicializada en cero: un valor por (estado, acción).

    Si el espacio de estados cabe en memoria se reserva completo como matriz
    de NumPy; si no (p. ej. limpieza con 2^N máscaras), se guardan las filas
    a medida que aparecen, también inicializadas en cero.
    """
    MAXIMO_DENSO = 2_000_000

    def __init__(self, dimensiones):
        self.dimensiones = list(dimensiones)
        self.total_estados = 1
        for tamano in self.dimensiones:
            self.total_estados *= tamano
        self.densa = self.total_estados <= self.MAXIMO_DENSO
        if self.densa:
            self.valores = np.zeros((self.total_estados, len(ACCIONES)))
        else:
            self.valores = {}
        self.visitados = set()

    def _indice(self, estado):
        indice = 0
        for valor, tamano in zip(estado, self.dimensiones):
            indice = indice * tamano + valor
        return indice

    def __getitem__(self, estado):
        indice = self._indice(estado)
        self.visitados.add(indice)
        if self.densa:
            return self.valores[indice]
        fila = self.valores.get(indice)
        if fila is None:
            fila = self.valores[indice] = np.zeros(len(ACCIONES))
        return fila


class Agente:
    def __init__(self, alfa=.1, gamma=.95, metodo="plan", dimensiones=None):
        # Una tabla dispersa evita reservar millones de filas cuando el estado
        # también incorpora batería y fase del enemigo.
        self.metodo = metodo
        if metodo == "tabla_q":
            self.tabla_q = TablaQ(dimensiones)
        else:
            self.tabla_q = defaultdict(lambda: np.zeros(4, dtype=float))
        self.exploracion = 1.0
        self.alfa, self.gamma = alfa, gamma
        self.politica = {}
        self.ruta_planeada = []
        self.acciones_planeadas = []
        self._paso_plan = 0
        self.ruta_enemigo = []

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
        if self.metodo == "tabla_q":
            # Visualización: ε = 0 y sin actualizar Q (solo se lee la tabla).
            return self.elegir_accion(estado, explorar=False)
        if self._paso_plan < len(self.acciones_planeadas):
            accion = self.acciones_planeadas[self._paso_plan]
            self._paso_plan += 1
            return accion
        if estado in self.politica:
            return self.politica[estado]
        return self.elegir_accion(estado, explorar=False, acciones=acciones)

    def reiniciar_ejecucion(self):
        self._paso_plan = 0

def _transicion(laberinto, estado, accion):
    """Transición pura usada por el planificador sin alterar la animación."""
    posicion, bateria, indice = estado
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
        indice_nuevo = (indice + 1) % len(laberinto.ruta_enemigo)
        enemigo_nuevo = laberinto.ruta_enemigo[indice_nuevo]
        if (siguiente == enemigo_nuevo
                or (siguiente == enemigo_anterior and posicion == enemigo_nuevo)):
            return None

    if laberinto.usa_bateria and bateria_nueva <= 0:
        return None
    return siguiente, bateria_nueva, indice_nuevo


def _distancias_a_recarga(laberinto):
    """Distancia real a inicio o fin (por cualquier casilla transitable) para
    conservar batería de regreso."""
    return laberinto._distancias_recarga(laberinto.paredes, laberinto.obstaculos)


def _buscar(laberinto, inicial, objetivo, distancias=None,
            conservar_regreso=False):
    """BFS temporal: contempla batería y la fase exacta del enemigo."""
    pendientes = deque([inicial])
    padres = {inicial: None}
    acciones = {}
    final = None
    while pendientes:
        actual = pendientes.popleft()
        for accion in range(4):
            siguiente = _transicion(laberinto, actual, accion)
            if siguiente is None or siguiente in padres:
                continue
            posicion, bateria, _ = siguiente
            if (conservar_regreso and laberinto.usa_bateria
                    and bateria < distancias.get(posicion, float("inf"))):
                continue
            padres[siguiente] = actual
            acciones[siguiente] = accion
            if objetivo(siguiente):
                final = siguiente
                pendientes.clear()
                break
            pendientes.append(siguiente)
    if final is None:
        return None
    ruta = []
    actual = final
    while padres[actual] is not None:
        ruta.append(acciones[actual])
        actual = padres[actual]
    return list(reversed(ruta))


def _aplicar(laberinto, estado, acciones, visitadas, recorrido):
    for accion in acciones:
        estado = _transicion(laberinto, estado, accion)
        if estado is None:
            return None
        visitadas.add(estado[0])
        recorrido.append(estado[0])
    return estado


def planificar(laberinto, agente):
    """Planea una cobertura completa, segura y terminada en la salida."""
    if laberinto.objetivo == "tesoro":
        return _planificar_tesoro(laberinto, agente)
    estado = (laberinto.inicio, laberinto.capacidad_bateria, 0)
    visitadas = {laberinto.inicio}
    recorrido = [laberinto.inicio]
    plan = []
    objetivo_total = set(laberinto.casillas_limpiables)
    distancias = _distancias_a_recarga(laberinto)

    while visitadas != objetivo_total:
        no_visitadas = objetivo_total - visitadas
        tramo = _buscar(
            laberinto, estado,
            lambda candidato: candidato[0] in no_visitadas,
            distancias, conservar_regreso=laberinto.usa_bateria)
        if tramo is None:
            # Si ya no se puede progresar con una reserva segura, vuelve a una
            # estación y comienza una nueva salida con la batería completa.
            if not laberinto.usa_bateria or estado[0] in laberinto.recargas:
                return False
            tramo = _buscar(
                laberinto, estado,
                lambda candidato: candidato[0] in laberinto.recargas)
            if tramo is None:
                return False
        estado = _aplicar(laberinto, estado, tramo, visitadas, recorrido)
        if estado is None:
            return False
        plan.extend(tramo)

    if estado[0] != laberinto.salida:
        tramo = _buscar(
            laberinto, estado,
            lambda candidato: candidato[0] == laberinto.salida)
        if tramo is None:
            return False
        estado = _aplicar(laberinto, estado, tramo, visitadas, recorrido)
        if estado is None:
            return False
        plan.extend(tramo)

    agente.acciones_planeadas = plan
    agente.ruta_planeada = recorrido
    agente.ruta_enemigo = list(laberinto.ruta_enemigo)
    agente.reiniciar_ejecucion()
    return True


def _planificar_tesoro(laberinto, agente):
    """Ruta de máxima recompensa: tesoros primero y luego la meta (Dijkstra).

    Cada tesoro se recoge exactamente una vez en toda ruta válida, así que su
    premio es constante y basta con minimizar el costo de pasos y lodo.
    """
    tesoros = list(laberinto.tesoros)
    completo = (1 << len(tesoros)) - 1
    costo_paso = -laberinto.penalizaciones["paso"]
    costo_lodo = -laberinto.penalizaciones["lodo"]
    inicial = ((laberinto.inicio, laberinto.capacidad_bateria, 0), 0)
    costos, padres = {inicial: 0}, {inicial: None}
    cola, contador, final = [(0, 0, inicial)], 1, None
    while cola:
        costo, _, nodo = heapq.heappop(cola)
        if costo > costos[nodo]:
            continue
        estado, mascara = nodo
        if estado[0] == laberinto.salida and mascara == completo:
            final = nodo
            break
        for accion in range(4):
            siguiente = _transicion(laberinto, estado, accion)
            if siguiente is None:
                continue
            posicion = siguiente[0]
            nueva = mascara
            if posicion in tesoros:
                nueva |= 1 << tesoros.index(posicion)
            paso = costo_lodo if posicion in laberinto.lodo else costo_paso
            nodo_nuevo = (siguiente, nueva)
            if costo + paso < costos.get(nodo_nuevo, float("inf")):
                costos[nodo_nuevo] = costo + paso
                padres[nodo_nuevo] = (nodo, accion)
                heapq.heappush(cola, (costo + paso, contador, nodo_nuevo))
                contador += 1
    if final is None:
        return False
    plan, recorrido, nodo = [], [], final
    while padres[nodo] is not None:
        recorrido.append(nodo[0][0])
        nodo, accion = padres[nodo]
        plan.append(accion)
    recorrido.append(laberinto.inicio)
    agente.acciones_planeadas = list(reversed(plan))
    agente.ruta_planeada = list(reversed(recorrido))
    agente.ruta_enemigo = list(laberinto.ruta_enemigo)
    agente.reiniciar_ejecucion()
    return True


def entrenar_tabla_q(laberinto, episodios=2500, alfa=.1, gamma=.95,
                     epsilon=1.0, epsilon_minimo=.05, informar_progreso=None):
    """Q-Learning tabular puro (sin planificador).

    - Tabla Q nueva, en cero, para este entorno.
    - Política ε-greedy sobre las 4 acciones (chocar también se aprende).
    - Q(s,a) ← Q(s,a) + α [r + γ max_a' Q(s',a') − Q(s,a)], sin el término
      futuro cuando s' es terminal.
    - Episodios: se reinicia el entorno y se conserva la tabla; ε baja de
      forma lineal hasta ε mínimo al 80 % de los episodios.
    """
    agente = Agente(alfa, gamma, metodo="tabla_q",
                    dimensiones=laberinto.dimensiones_q)
    limite_pasos = max(laberinto.filas * laberinto.columnas * 4,
                       laberinto.capacidad_bateria * 3)
    intervalo = max(1, episodios // 100)
    tramo = max(1, int(episodios * .8))
    exitos = 0
    for episodio in range(episodios):
        agente.exploracion = max(
            epsilon_minimo,
            epsilon - (epsilon - epsilon_minimo) * episodio / tramo)
        laberinto.reiniciar()
        estado = laberinto.estado_q
        for _ in range(limite_pasos):
            accion = agente.elegir_accion(estado)
            _, recompensa, terminado = laberinto.mover(accion)
            siguiente = laberinto.estado_q
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            estado = siguiente
            if terminado:
                break
        exitos += laberinto.resultado == "salida"
        if informar_progreso and episodio % intervalo == 0:
            informar_progreso(episodio * 95 // episodios)
    agente.exploracion = 0.0
    agente.episodios_exitosos = exitos
    agente.ruta_enemigo = list(laberinto.ruta_enemigo)
    agente.evaluacion = evaluar_politica(laberinto, agente)
    laberinto.reiniciar()
    if informar_progreso:
        informar_progreso(100)
    return agente


def evaluar_politica(laberinto, agente, limite=None):
    """Recorre la política greedy (ε = 0, sin aprender) y resume el resultado."""
    laberinto.reiniciar()
    limite = limite or max(500, len(laberinto.casillas_limpiables) * 10)
    pasos = 0
    while not laberinto.terminado and pasos < limite:
        laberinto.mover(agente.elegir_accion(laberinto.estado_q, explorar=False))
        pasos += 1
    resultado = laberinto.resultado, pasos, laberinto.puntuacion
    laberinto.reiniciar()
    return resultado


def entrenar(laberinto, episodios=2500, informar_progreso=None, alfa=.1,
             gamma=.95, epsilon=1.0, epsilon_minimo=.05):
    """Método "Plan + Q": Q-Learning de exploración y luego un planificador
    que garantiza una ruta válida para la demostración."""
    agente = Agente(alfa, gamma)
    agente.exploracion = epsilon
    limite_pasos = max(laberinto.filas * laberinto.columnas * 4,
                       laberinto.capacidad_bateria * 3)
    intervalo = max(1, episodios // 100)
    for episodio in range(episodios):
        laberinto.reiniciar()
        estado = laberinto.estado_aprendizaje
        for _ in range(limite_pasos):
            validas = laberinto.acciones_validas()
            accion = agente.elegir_accion(estado, acciones=validas)
            _, recompensa, terminado = laberinto.mover(accion)
            siguiente = laberinto.estado_aprendizaje
            agente.aprender(estado, accion, recompensa, siguiente, terminado)
            estado = siguiente
            if terminado:
                break
        agente.exploracion = max(epsilon_minimo, agente.exploracion * .999)
        if informar_progreso and episodio % intervalo == 0:
            informar_progreso(episodio * 90 // episodios)

    # La política planificada garantiza el camino mínimo/seguro y evita que
    # una mala muestra aleatoria deje la demostración sin solución.
    if informar_progreso:
        informar_progreso(92)
    encontro_plan = planificar(laberinto, agente)
    if not encontro_plan and laberinto.usa_enemigo:
        # La ubicación del bucle es aleatoria. Se prueban otras patrullas de la
        # misma longitud cuando una bloquea un cuello de botella del tablero.
        for _ in range(30):
            laberinto.ruta_enemigo = laberinto._crear_ruta_enemigo()
            laberinto.reiniciar()
            if planificar(laberinto, agente):
                encontro_plan = True
                break
    laberinto.reiniciar()
    if informar_progreso:
        informar_progreso(100)
    return agente
