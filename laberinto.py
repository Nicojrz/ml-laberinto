# entornos de cuadrícula: base común y laberinto con tesoros y enemigo opcional
from collections import deque
import random

# arriba, abajo, izquierda, derecha
ACCIONES = ((-1, 0), (1, 0), (0, -1), (0, 1))
MAXIMO_LADO = 20
MAXIMO_TESOROS = 8
# sin ciclos el enemigo puede bloquear un pasillo único
MINIMO_ATAJOS_ENEMIGO = 5


def choca(ruta, anterior, posicion, fase):
    # tras la acción el enemigo pasa a la fase siguiente: hay choque si terminan en la
    # misma casilla o si se cruzan de frente
    antes, despues = ruta[fase], ruta[(fase + 1) % len(ruta)]
    return posicion == despues or (posicion == antes and anterior == despues)


def arista(origen, destino):
    # una pared se guarda igual sin importar el orden de sus casillas
    return tuple(sorted((origen, destino)))


class Tablero:
    # cuadrícula con paredes y obstáculos; cada subclase define sus reglas y su estado
    RECOMPENSAS = {}

    def __init__(self, filas, columnas, inicio, salida, recompensas=None):
        if not 2 <= filas <= MAXIMO_LADO or not 2 <= columnas <= MAXIMO_LADO:
            raise ValueError(f"El tablero debe medir entre 2×2 y {MAXIMO_LADO}×{MAXIMO_LADO}.")
        self.filas, self.columnas = filas, columnas
        self.inicio, self.salida = tuple(inicio), tuple(salida)
        if self.inicio == self.salida:
            raise ValueError("El inicio y el fin deben ser diferentes.")
        if not self.dentro(self.inicio) or not self.dentro(self.salida):
            raise ValueError("El inicio o el fin están fuera del tablero.")
        self.recompensas = {**self.RECOMPENSAS, **(recompensas or {})}
        self.paredes, self.obstaculos, self.lodo = set(), set(), set()
        self.tesoros, self.ruta_enemigo, self.objetivos = [], [], []
        self.tesoros_recogidos = set()
        self.recargas = set()
        self._distancias = {}

    # ---------- geometría ----------

    @property
    def casillas(self):
        return [(f, c) for f in range(self.filas) for c in range(self.columnas)]

    def celda(self, casilla):
        # número de la casilla en orden fila mayor
        return casilla[0] * self.columnas + casilla[1]

    def dentro(self, casilla):
        return 0 <= casilla[0] < self.filas and 0 <= casilla[1] < self.columnas

    def transitable(self, origen, destino):
        # se puede pasar si el destino existe, no es obstáculo y no hay pared
        return (self.dentro(destino) and destino not in self.obstaculos
                and arista(origen, destino) not in self.paredes)

    def vecinos(self, casilla):
        candidatos = ((casilla[0] + df, casilla[1] + dc) for df, dc in ACCIONES)
        return [v for v in candidatos if self.transitable(casilla, v)]

    def _bfs(self, origenes):
        # distancia mínima en pasos (respetando paredes) desde los orígenes
        distancias = {origen: 0 for origen in origenes}
        pendientes = deque(origenes)
        while pendientes:
            casilla = pendientes.popleft()
            for vecino in self.vecinos(casilla):
                if vecino not in distancias:
                    distancias[vecino] = distancias[casilla] + 1
                    pendientes.append(vecino)
        return distancias

    def distancias(self, casilla):
        # distancias desde una casilla, calculadas una sola vez (el tablero ya no cambia)
        if casilla not in self._distancias:
            self._distancias[casilla] = self._bfs([casilla])
        return self._distancias[casilla]

    @property
    def limite_pasos(self):
        # pasos máximos de un episodio o de la ejecución visual
        return max(500, 4 * self.filas * self.columnas, 10 * len(self.objetivos))

    # elementos que solo existen en algunos modos (para dibujar)
    casilla_objetivo = None
    posicion_enemigo = None

    # ---------- dinámica ----------

    def reiniciar(self):
        self.posicion = self.inicio
        self.puntuacion = self.pasos = 0
        self.terminado, self.resultado = False, None
        return self.estado

    def _terminar(self, resultado):
        # fin del episodio; la recompensa se llama igual que el resultado
        self.terminado, self.resultado = True, resultado
        return self.recompensas[resultado]

    def mover(self, accion):
        # aplica una acción y devuelve (estado nuevo, recompensa, terminado)
        if self.terminado:
            return self.estado, 0, True
        anterior = self.posicion
        df, dc = ACCIONES[accion]
        siguiente = anterior[0] + df, anterior[1] + dc
        self.pasos += 1
        if self.transitable(anterior, siguiente):
            self.posicion = siguiente
            recompensa = self._recompensa_movimiento(anterior, siguiente)
        else:
            recompensa = self.recompensas["obstaculo"]
        recompensa += self._despues_de_mover(anterior)
        self.puntuacion += recompensa
        return self.estado, recompensa, self.terminado

    def _recompensa_movimiento(self, anterior, casilla):
        raise NotImplementedError

    def _despues_de_mover(self, anterior):
        # reglas que se aplican tras cada acción (enemigo, batería, meta)
        return 0


class Laberinto(Tablero):
    # laberinto con paredes, lodo y tesoros; se resuelve con la ecuación de bellman
    RECOMPENSAS = {"paso": -1, "obstaculo": -10, "lodo": -2, "enemigo": -200,
                   "tesoro": 10, "salida": 0}

    def __init__(self, distribucion=None, *, filas=11, columnas=11, inicio=(0, 0),
                 salida=None, aperturas=10, cantidad_lodo=0, cantidad_tesoros=0,
                 recompensas=None, tesoro_obligatorio=True, enemigo=False,
                 pasos_enemigo=6, ruta_enemigo=None):
        super().__init__(filas, columnas, inicio, salida or (filas - 1, columnas - 1),
                         recompensas)
        self.tesoro_obligatorio = tesoro_obligatorio
        self.usa_enemigo = enemigo
        self.pasos_enemigo = max(1, int(pasos_enemigo))
        if distribucion is None:
            self._generar(aperturas, cantidad_lodo, cantidad_tesoros)
        else:
            self._usar_distribucion(*distribucion)
        if enemigo:
            self.ruta_enemigo = list(ruta_enemigo or self._crear_ruta_enemigo())
        self.reiniciar()

    @classmethod
    def desde_cuadricula(cls, cuadricula, mapeo, paredes=(), **reglas):
        # construye el laberinto desde una matriz de símbolos y su significado
        filas = len(cuadricula)
        columnas = len(cuadricula[0]) if filas else 0
        if filas < 2 or columnas < 2 or any(len(f) != columnas for f in cuadricula):
            raise ValueError("La cuadrícula debe ser rectangular y medir al menos 2×2.")
        posiciones = {tipo: [] for tipo in ("inicio", "fin", "obstaculo", "lodo", "tesoro")}
        for fila, renglon in enumerate(cuadricula):
            for columna, simbolo in enumerate(renglon):
                tipo = mapeo.get(simbolo)
                if tipo in posiciones:
                    posiciones[tipo].append((fila, columna))
        if len(posiciones["inicio"]) != 1 or len(posiciones["fin"]) != 1:
            raise ValueError("Debe existir exactamente un inicio y un fin.")
        distribucion = ({arista(tuple(a), tuple(b)) for a, b in paredes},
                        posiciones["tesoro"], posiciones["lodo"], posiciones["obstaculo"])
        return cls(distribucion, filas=filas, columnas=columnas,
                   inicio=posiciones["inicio"][0], salida=posiciones["fin"][0], **reglas)

    @property
    def distribucion(self):
        return self.paredes, list(self.tesoros), self.lodo, self.obstaculos

    @property
    def reglas(self):
        return {"recompensas": self.recompensas, "tesoro_obligatorio": self.tesoro_obligatorio,
                "enemigo": self.usa_enemigo, "pasos_enemigo": self.pasos_enemigo}

    def rehacer(self, ruta_enemigo=None, **cambios):
        # mismo tablero con otras reglas; sin ruta nueva, la patrulla se conserva si el
        # enemigo no cambió y si no se genera otra al azar
        reglas = {**self.reglas, **cambios}
        if ruta_enemigo is None and (reglas["enemigo"], reglas["pasos_enemigo"]) == (
                self.usa_enemigo, self.pasos_enemigo):
            ruta_enemigo = self.ruta_enemigo
        return Laberinto(self.distribucion, filas=self.filas, columnas=self.columnas,
                         inicio=self.inicio, salida=self.salida,
                         ruta_enemigo=ruta_enemigo, **reglas)

    def clonar(self):
        # copia idéntica (misma patrulla) para entrenar sin mover el tablero visible
        return self.rehacer()

    # ---------- generación e importación ----------

    def _generar(self, aperturas, cantidad_lodo, cantidad_tesoros):
        if cantidad_lodo < 0 or not 0 <= cantidad_tesoros <= MAXIMO_TESOROS:
            raise ValueError("Cantidades de lodo o tesoros no válidas.")
        if not 0 <= aperturas <= 100:
            raise ValueError("Los atajos deben estar entre 0 y 100 %.")
        if self.usa_enemigo:
            aperturas = max(aperturas, MINIMO_ATAJOS_ENEMIGO)
        self.paredes = self._paredes_aleatorias(aperturas)
        casillas = [c for c in self.casillas if c not in (self.inicio, self.salida)]
        if cantidad_lodo + cantidad_tesoros > len(casillas):
            raise ValueError("Hay más lodo y tesoros que casillas disponibles.")
        self.tesoros = random.sample(casillas, cantidad_tesoros)
        libres = [c for c in casillas if c not in self.tesoros]
        self.lodo = set(random.sample(libres, cantidad_lodo))

    def _paredes_aleatorias(self, aperturas):
        # árbol en profundidad (un camino entre cada par) y luego se abren atajos
        todas = {arista((f, c), (f + df, c + dc))
                 for f, c in self.casillas for df, dc in ((1, 0), (0, 1))
                 if f + df < self.filas and c + dc < self.columnas}
        abiertas, visitadas, pila = set(), {self.inicio}, [self.inicio]
        while pila:
            actual = pila[-1]
            vecinos = [(actual[0] + df, actual[1] + dc) for df, dc in ACCIONES]
            vecinos = [v for v in vecinos if self.dentro(v) and v not in visitadas]
            if not vecinos:
                pila.pop()
                continue
            siguiente = random.choice(vecinos)
            abiertas.add(arista(actual, siguiente))
            visitadas.add(siguiente)
            pila.append(siguiente)
        cerradas = list(todas - abiertas)
        random.shuffle(cerradas)
        # el porcentaje de atajos es la parte de las paredes restantes que se quita
        return set(cerradas[len(cerradas) * aperturas // 100:])

    def _usar_distribucion(self, paredes, tesoros, lodo, obstaculos):
        # inicio y fin siempre quedan libres
        reservadas = {self.inicio, self.salida}
        self.paredes = set(paredes)
        self.tesoros = list(tesoros)
        self.lodo = set(lodo) - reservadas
        self.obstaculos = set(obstaculos) - reservadas
        ocupadas = set(self.tesoros) | self.lodo | self.obstaculos
        if any(not self.dentro(casilla) for casilla in ocupadas):
            raise ValueError("La distribución contiene casillas fuera de rango.")
        if len(ocupadas) != len(self.tesoros) + len(self.lodo) + len(self.obstaculos):
            raise ValueError("Una casilla no puede tener dos significados.")
        if len(self.tesoros) > MAXIMO_TESOROS:
            raise ValueError(f"Se permiten como máximo {MAXIMO_TESOROS} tesoros.")
        alcanzables = self._bfs([self.inicio])
        if self.salida not in alcanzables:
            raise ValueError("No existe un camino entre el inicio y el fin.")
        if len(alcanzables) != self.filas * self.columnas - len(self.obstaculos):
            raise ValueError(
                "Todas las casillas transitables deben estar conectadas al inicio.")

    # ---------- enemigo ----------

    def _crear_ruta_enemigo(self, intentos=60):
        # se prueban patrullas al azar hasta que la meta y los tesoros sigan alcanzables
        ruta = []
        for _ in range(intentos):
            ruta = self._patrulla_aleatoria()
            if self.patrulla_segura(ruta):
                break
        return ruta

    def _patrulla_aleatoria(self):
        # camino simple de pasos_enemigo pasos que se recorre de ida y vuelta
        reservadas = {self.inicio, self.salida}
        libres = set(self._bfs([self.inicio])) - reservadas
        if not libres:
            return []
        # se prefieren cruces alejados del inicio y del fin
        alejadas = [p for p in libres
                    if min(abs(p[0] - r[0]) + abs(p[1] - r[1]) for r in reservadas) >= 2
                    and len(self.vecinos(p)) >= 3]
        inicio = random.choice(alejadas or sorted(libres))
        mejor, presupuesto = [inicio], [5000]

        def extender(camino):
            # búsqueda en profundidad aleatoria con un límite de intentos
            nonlocal mejor
            if len(camino) > len(mejor):
                mejor = list(camino)
            if len(camino) - 1 == self.pasos_enemigo or presupuesto[0] <= 0:
                return len(camino) - 1 == self.pasos_enemigo
            presupuesto[0] -= 1
            siguientes = [v for v in self.vecinos(camino[-1])
                          if v in libres and v not in camino]
            random.shuffle(siguientes)
            for vecino in siguientes:
                camino.append(vecino)
                if extender(camino):
                    return True
                camino.pop()
            return False

        extender([inicio])
        return mejor + mejor[-2:0:-1]

    def error_en_ruta(self, celdas):
        # motivo por el que las casillas no sirven como ruta del enemigo (None si sirven)
        if not celdas:
            return "La ruta está vacía."
        alcanzables = self.distancias(self.inicio)
        if any(c in (self.inicio, self.salida) or c not in alcanzables for c in celdas):
            return "El enemigo no puede pisar el inicio, el fin ni obstáculos."
        if len(set(celdas)) != len(celdas):
            return "Una casilla no puede repetirse en la ruta."
        if any(b not in self.vecinos(a) for a, b in zip(celdas, celdas[1:])):
            return "Las casillas deben ser contiguas (sin pared en medio)."
        return None

    def ruta_desde_celdas(self, celdas, cerrada=False):
        # la primera casilla es donde empieza el enemigo; una ruta cerrada se recorre en
        # circuito y una abierta de ida y vuelta (una sola casilla: enemigo quieto)
        error = self.error_en_ruta(celdas)
        if error is None and cerrada and (
                len(celdas) < 3 or celdas[0] not in self.vecinos(celdas[-1])):
            error = "Para cerrar el circuito la primera casilla debe ser vecina de la última."
        if error:
            raise ValueError(error)
        return list(celdas) if cerrada else list(celdas) + list(celdas[-2:0:-1])

    def patrulla_segura(self, ruta):
        # ¿desde el inicio se alcanza cada tesoro y luego la meta sin chocar con el enemigo?
        if not ruta:
            return True
        largo = len(ruta)
        inicial = (self.inicio, 0)
        alcanzados, pendientes, anteriores = {inicial}, deque([inicial]), {}
        while pendientes:
            nodo = pendientes.popleft()
            posicion, fase = nodo
            for df, dc in ACCIONES:
                siguiente = posicion[0] + df, posicion[1] + dc
                if not self.transitable(posicion, siguiente):
                    siguiente = posicion
                if choca(ruta, posicion, siguiente, fase):
                    continue
                sucesor = siguiente, (fase + 1) % largo
                anteriores.setdefault(sucesor, []).append(nodo)
                if sucesor not in alcanzados:
                    alcanzados.add(sucesor)
                    pendientes.append(sucesor)
        # hacia atrás: nodos desde los que se puede llegar a la meta
        utiles = {n for n in alcanzados if n[0] == self.salida}
        pendientes = deque(utiles)
        while pendientes:
            for anterior in anteriores.get(pendientes.popleft(), ()):
                if anterior not in utiles:
                    utiles.add(anterior)
                    pendientes.append(anterior)
        seguras = {posicion for posicion, _ in utiles}
        return inicial in utiles and seguras.issuperset(self.tesoros)

    @property
    def posicion_enemigo(self):
        return self.ruta_enemigo[self.indice_enemigo] if self.ruta_enemigo else None

    # ---------- estado y dinámica ----------

    def reiniciar(self):
        self.tesoros_recogidos = set()
        self.indice_enemigo = 0
        return super().reiniciar()

    @property
    def dimensiones(self):
        # (tesoros que se poseen, posición[, fase del enemigo]); la máscara solo crece
        dimensiones = (1 << len(self.tesoros), self.filas * self.columnas)
        return dimensiones + ((len(self.ruta_enemigo),) if self.ruta_enemigo else ())

    @property
    def estado(self):
        mascara = sum(1 << i for i, t in enumerate(self.tesoros)
                      if t in self.tesoros_recogidos)
        estado = (mascara, self.celda(self.posicion))
        return estado + ((self.indice_enemigo,) if self.ruta_enemigo else ())

    def _recompensa_movimiento(self, anterior, casilla):
        # una sola recompensa por acción: tesoro nuevo, meta, lodo o paso
        if casilla in self.tesoros and casilla not in self.tesoros_recogidos:
            self.tesoros_recogidos.add(casilla)
            return self.recompensas["tesoro"]
        todos = len(self.tesoros_recogidos) == len(self.tesoros)
        if casilla == self.salida and (todos or not self.tesoro_obligatorio):
            return self._terminar("salida")
        return self.recompensas["lodo" if casilla in self.lodo else "paso"]

    def _despues_de_mover(self, anterior):
        if not self.ruta_enemigo:
            return 0
        choque = choca(self.ruta_enemigo, anterior, self.posicion, self.indice_enemigo)
        self.indice_enemigo = (self.indice_enemigo + 1) % len(self.ruta_enemigo)
        return self._terminar("enemigo") if choque else 0
