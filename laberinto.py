"""Reglas, generación e importación de laberintos."""
from collections import deque
import random

TAMANO, CANTIDAD_LODO, APERTURAS = 11, 20, 10
# En un laberinto sin ciclos el enemigo puede bloquear un pasillo único.
MINIMO_ATAJOS_ENEMIGO = 5
ACCIONES = ((-1, 0), (1, 0), (0, -1), (0, 1))
MODOS = ("ruta", "bateria", "enemigo", "laberinto")
# "limpieza": recorrer todas las casillas y salir (modos ruta/batería/enemigo).
# "tesoro": recoger los tesoros y llegar a la meta; una recompensa por acción
# (modo laberinto).
OBJETIVOS = ("limpieza", "tesoro")
# Premios del modo laberinto cuando el mapa no indica otros.
RECOMPENSAS_LABERINTO = {"tesoro": 10, "salida": 0}
PENALIZACIONES_PREDETERMINADAS = {
    "paso": -1,
    "obstaculo": -10,
    "lodo": -2,
    "bateria": -200,
    "enemigo": -200,
    "salida": 100,
    "tesoro": 50,
    # Premio por limpiar la siguiente casilla del orden de limpieza.
    "limpiar": 10,
}


def arista(origen, destino):
    """Representa una conexión sin importar el orden de sus casillas."""
    return tuple(sorted((origen, destino)))


class Laberinto:
    def __init__(self, tesoro_obligatorio=False, distribucion=None, *,
                 filas=TAMANO, columnas=TAMANO, inicio=None, salida=None,
                 aperturas=APERTURAS,
                 cantidad_lodo=CANTIDAD_LODO,
                 cantidad_tesoros=None, modo="ruta", penalizaciones=None,
                 pasos_enemigo=1, ruta_enemigo=None, objetivo=None,
                 inicio_enemigo=None, bateria=None, ajustar_bateria=False):
        if not 2 <= filas <= 20 or not 2 <= columnas <= 20:
            raise ValueError("El laberinto debe medir entre 2×2 y 20×20.")

        if modo not in MODOS:
            raise ValueError(f"Modo no válido: {modo}.")
        if objetivo is None:
            objetivo = "tesoro" if modo == "laberinto" else "limpieza"
        if objetivo not in OBJETIVOS:
            raise ValueError(f"Objetivo no válido: {objetivo}.")
        self.objetivo = objetivo
        # Con objetivo "tesoro" el tesoro siempre es obligatorio.
        self.tesoro_obligatorio = tesoro_obligatorio or objetivo == "tesoro"
        self.modo = modo
        self.penalizaciones = dict(PENALIZACIONES_PREDETERMINADAS)
        if penalizaciones:
            self.penalizaciones.update(penalizaciones)
        # Pasos que da el enemigo por su camino fijo antes de dar la vuelta.
        self.pasos_enemigo = max(1, int(pasos_enemigo))
        self.inicio_enemigo = tuple(inicio_enemigo) if inicio_enemigo else None
        self._bateria = bateria
        self.filas, self.columnas = filas, columnas
        self.inicio = inicio or (0, 0)
        self.salida = salida or (filas - 1, columnas - 1)
        if self.inicio == self.salida:
            raise ValueError("El inicio y el fin deben ser diferentes.")
        if not self._dentro(self.inicio) or not self._dentro(self.salida):
            raise ValueError("El inicio o el fin están fuera del laberinto.")

        if distribucion is None:
            self.distribucion = self._generar(
                aperturas, cantidad_lodo, cantidad_tesoros)
        else:
            if len(distribucion) == 3:
                paredes, tesoros, lodo = distribucion
                distribucion = paredes, tesoros, lodo, set()
            paredes, tesoros, lodo, obstaculos = distribucion
            # En los modos con batería, las cuatro esquinas siempre son zonas
            # transitables de recarga, incluso en cuadrículas importadas.
            obstaculos = set(obstaculos) - self.recargas
            self.distribucion = (set(paredes), list(tesoros),
                                 set(lodo) - self.recargas, obstaculos)
            self._validar_distribucion()
        if distribucion is None and self.modo != "ruta":
            paredes, tesoros, lodo, obstaculos = self.distribucion
            self.distribucion = (paredes, [t for t in tesoros if t not in self.recargas],
                                 lodo - self.recargas, obstaculos - self.recargas)
        paredes, _, _, obstaculos = self.distribucion
        alcanzables = self._alcanzables(paredes, obstaculos)
        if self.usa_bateria and ajustar_bateria:
            # Mapas cargados: la batería sube al mínimo que permite llegar al
            # fin y limpiar cada casilla volviendo a una recarga.
            self._bateria = self.bateria_minima(paredes, obstaculos, alcanzables)
        if self.usa_bateria:
            distancia = self._distancias_recarga(
                paredes, obstaculos, [self.inicio]).get(self.salida)
            if distancia is None or distancia > self.capacidad_bateria:
                raise ValueError(
                    f"con batería {self.capacidad_bateria} no se llega del "
                    f"inicio al fin ({distancia} pasos).")
            # Solo se puede limpiar una casilla si existe un viaje
            # recarga → casilla → recarga que cabe en una batería llena.
            costo = self._costo_viaje(paredes, obstaculos)
            alcanzables = {c for c in alcanzables
                           if costo[c] <= self.capacidad_bateria}
        self.casillas_limpiables = sorted(alcanzables)
        # Casillas transitables que la batería no permite atender.
        self.fuera_de_alcance = (len(self._alcanzables(paredes, obstaculos))
                                 - len(self.casillas_limpiables))
        self.orden_limpieza = self._ordenar_limpieza(paredes, obstaculos)
        self.ruta_enemigo = list(ruta_enemigo or [])
        if self.modo == "enemigo" and not self.ruta_enemigo:
            self.ruta_enemigo = self._crear_ruta_enemigo()
        self.reiniciar()

    @classmethod
    def desde_cuadricula(cls, cuadricula, mapeo, tesoro_obligatorio=False,
                         paredes=(), **configuracion):
        """Construye un laberinto desde una matriz y un mapa de símbolos."""
        filas = len(cuadricula)
        columnas = len(cuadricula[0]) if filas else 0
        if filas < 2 or columnas < 2 or any(len(fila) != columnas for fila in cuadricula):
            raise ValueError("La cuadrícula debe ser rectangular y medir al menos 2×2.")

        posiciones = {tipo: [] for tipo in ("inicio", "fin", "obstaculo",
                                             "lodo", "tesoro")}
        for fila, renglon in enumerate(cuadricula):
            for columna, simbolo in enumerate(renglon):
                tipo = mapeo.get(simbolo)
                if tipo in posiciones:
                    posiciones[tipo].append((fila, columna))

        if len(posiciones["inicio"]) != 1 or len(posiciones["fin"]) != 1:
            raise ValueError("Debe existir exactamente un inicio y un fin.")

        paredes = {arista(tuple(a), tuple(b)) for a, b in paredes}
        configuracion.setdefault("ajustar_bateria", True)
        distribucion = (paredes, posiciones["tesoro"], set(posiciones["lodo"]),
                        set(posiciones["obstaculo"]))
        return cls(tesoro_obligatorio, distribucion, filas=filas,
                   columnas=columnas, inicio=posiciones["inicio"][0],
                   salida=posiciones["fin"][0], **configuracion)

    @property
    def recargas(self):
        return {self.inicio, self.salida}

    @property
    def capacidad_bateria(self):
        """Suma de los lados (filas + columnas), o la mínima de un mapa
        cargado cuando esa suma no alcanza."""
        return self._bateria or self.filas + self.columnas

    def bateria_minima(self, paredes, obstaculos, alcanzables):
        distancia = self._distancias_recarga(
            paredes, obstaculos, [self.inicio]).get(self.salida, 0)
        costo = self._costo_viaje(paredes, obstaculos)
        necesaria = max([distancia] + [costo[c] for c in alcanzables])
        return max(self.filas + self.columnas, necesaria)

    @property
    def usa_bateria(self):
        return self.modo in ("bateria", "enemigo")

    @property
    def usa_enemigo(self):
        return self.modo == "enemigo"

    def _dentro(self, posicion):
        return (0 <= posicion[0] < self.filas
                and 0 <= posicion[1] < self.columnas)

    def _aristas(self):
        return [arista((fila, columna), (fila + df, columna + dc))
                for fila in range(self.filas) for columna in range(self.columnas)
                for df, dc in ((1, 0), (0, 1))
                if fila + df < self.filas and columna + dc < self.columnas]

    def _costo_viaje(self, paredes, obstaculos=frozenset()):
        """Largo mínimo de recarga → casilla → recarga para cada casilla."""
        desde = [self._distancias_recarga(paredes, obstaculos, [r])
                 for r in self.recargas]
        infinito = float("inf")
        costo = {}
        for f in range(self.filas):
            for c in range(self.columnas):
                d = [x.get((f, c), infinito) for x in desde]
                costo[(f, c)] = min(a + b for a in d for b in d)
        return costo

    def _distancias_recarga(self, paredes, obstaculos=frozenset(),
                            origenes=None):
        """Distancia real (respetando paredes) a la recarga más cercana."""
        origenes = list(origenes or self.recargas)
        distancias = {r: 0 for r in origenes}
        pendientes = deque(origenes)
        while pendientes:
            casilla = pendientes.popleft()
            for df, dc in ACCIONES:
                vecino = casilla[0] + df, casilla[1] + dc
                if (self._dentro(vecino) and vecino not in obstaculos
                        and vecino not in distancias
                        and arista(casilla, vecino) not in paredes):
                    distancias[vecino] = distancias[casilla] + 1
                    pendientes.append(vecino)
        return distancias

    def _ordenar_limpieza(self, paredes, obstaculos):
        """Orden fijo de limpieza: recorrido en profundidad desde el inicio.

        Guardar qué casillas están limpias exige 2^N estados; con un orden
        fijo basta guardar cuántas van (k), y la casilla siguiente suele ser
        vecina de la anterior.
        """
        limpiables = set(self.casillas_limpiables)
        orden, visitadas, pila = [], set(), [self.inicio]
        while pila:
            casilla = pila.pop()
            if casilla in visitadas:
                continue
            visitadas.add(casilla)
            orden.append(casilla)
            for df, dc in reversed(ACCIONES):
                vecino = casilla[0] + df, casilla[1] + dc
                if (vecino in limpiables and vecino not in visitadas
                        and vecino not in obstaculos
                        and arista(casilla, vecino) not in paredes):
                    pila.append(vecino)
        # Casillas limpiables a las que solo se llega cruzando otras que no lo
        # son (fuera del alcance de la batería): se agregan al final.
        orden += [c for c in self.casillas_limpiables if c not in visitadas]
        return orden

    def _alcanzables(self, paredes, obstaculos=frozenset()):
        if self.inicio in obstaculos:
            return set()
        visitadas, pendientes = {self.inicio}, deque([self.inicio])
        while pendientes:
            casilla = pendientes.popleft()
            for df, dc in ACCIONES:
                siguiente = casilla[0] + df, casilla[1] + dc
                if (self._dentro(siguiente) and siguiente not in obstaculos
                        and siguiente not in visitadas
                        and arista(casilla, siguiente) not in paredes):
                    visitadas.add(siguiente)
                    pendientes.append(siguiente)
        return visitadas

    def _generar_laberinto(self, cantidad_lodo, cantidad_tesoros, aperturas=10):
        """Laberinto con paredes: árbol DFS más algunos atajos para ciclos."""
        todas = set(self._aristas())
        abiertas, visitadas = set(), {self.inicio}
        pila = [self.inicio]
        while pila:
            actual = pila[-1]
            vecinos = [(actual[0] + df, actual[1] + dc) for df, dc in ACCIONES]
            vecinos = [v for v in vecinos if self._dentro(v) and v not in visitadas]
            if not vecinos:
                pila.pop()
                continue
            siguiente = random.choice(vecinos)
            abiertas.add(arista(actual, siguiente))
            visitadas.add(siguiente)
            pila.append(siguiente)
        cerradas = list(todas - abiertas)
        random.shuffle(cerradas)
        # Abrir un porcentaje de las paredes restantes crea rutas alternativas
        # (lodo vs. rodeo), que es donde las recompensas cambian la decisión.
        paredes = set(cerradas[len(cerradas) * aperturas // 100:])
        if self.usa_bateria:
            self._acercar_recargas(paredes)
        casillas = [(f, c) for f in range(self.filas)
                    for c in range(self.columnas)
                    if (f, c) not in (self.inicio, self.salida)]
        if cantidad_lodo + cantidad_tesoros > len(casillas):
            raise ValueError("Hay más lodo y tesoros que casillas disponibles.")
        tesoros = random.sample(casillas, cantidad_tesoros)
        libres = [c for c in casillas if c not in tesoros]
        lodo = set(random.sample(libres, cantidad_lodo))
        return paredes, tesoros, lodo, set()

    def _abrir_camino_directo(self, paredes, origen, destino):
        """Abre un camino monotónico (largo = distancia Manhattan)."""
        df = 1 if destino[0] >= origen[0] else -1
        dc = 1 if destino[1] >= origen[1] else -1
        movimientos = ([(df, 0)] * abs(destino[0] - origen[0])
                       + [(0, dc)] * abs(destino[1] - origen[1]))
        random.shuffle(movimientos)
        actual = origen
        for paso in movimientos:
            siguiente = actual[0] + paso[0], actual[1] + paso[1]
            paredes.discard(arista(actual, siguiente))
            actual = siguiente

    def _acercar_recargas(self, paredes):
        """Abre paredes hasta que inicio → fin y toda casilla quepan en la
        batería (filas + columnas): recarga → casilla → recarga ≤ batería."""
        capacidad = self.capacidad_bateria
        self._abrir_camino_directo(paredes, self.inicio, self.salida)
        imposibles = set()
        while True:
            costo = self._costo_viaje(paredes)
            lejanas = [c for c, v in costo.items()
                       if v > capacidad and c not in imposibles]
            if not lejanas:
                return
            lejana = max(lejanas, key=costo.get)
            cercana = min(self.recargas, key=lambda r: abs(r[0] - lejana[0])
                          + abs(r[1] - lejana[1]))
            self._abrir_camino_directo(paredes, lejana, cercana)
            if self._costo_viaje(paredes)[lejana] > capacidad:
                imposibles.add(lejana)

    def _generar(self, aperturas, cantidad_lodo, cantidad_tesoros):
        """Todos los modos generan laberintos con paredes (sin obstáculos)."""
        cantidad_tesoros = 2 if cantidad_tesoros is None else cantidad_tesoros
        if cantidad_lodo < 0 or not 0 <= cantidad_tesoros <= 8:
            raise ValueError("Cantidades de lodo o tesoros no válidas.")
        if not 0 <= aperturas <= 100:
            raise ValueError("Los atajos deben estar entre 0 y 100 %.")
        if self.modo == "enemigo":
            aperturas = max(aperturas, MINIMO_ATAJOS_ENEMIGO)
        return self._generar_laberinto(cantidad_lodo, cantidad_tesoros, aperturas)

    def _crear_ruta_enemigo(self, intentos=60):
        """Patrulla que no deja ninguna casilla imposible de limpiar.

        Una patrulla aleatoria puede encerrar un callejón sin salida; se
        prueban otras hasta encontrar una segura (o se usa la última).
        """
        ruta = []
        for _ in range(intentos):
            ruta = self._trazar_ruta_enemigo()
            if self._patrulla_segura(ruta):
                break
        return ruta

    def _patrulla_segura(self, ruta):
        """¿Se puede limpiar cada casilla sin chocar con el enemigo ni agotar
        la batería, y volver después a una recarga?

        Búsqueda en (posición, fase, batería): hacia adelante desde el
        inicio y luego hacia atrás desde las recargas.
        """
        if not ruta:
            return True
        paredes, _, _, obstaculos = self.distribucion
        largo, capacidad = len(ruta), self.capacidad_bateria
        recargas = self.recargas

        def sucesores(nodo):
            posicion, fase, bateria = nodo
            fase_nueva = (fase + 1) % largo
            antes, despues = ruta[fase], ruta[fase_nueva]
            for df, dc in ACCIONES:
                siguiente = posicion[0] + df, posicion[1] + dc
                if (not self._dentro(siguiente) or siguiente in obstaculos
                        or arista(posicion, siguiente) in paredes):
                    siguiente = posicion
                if siguiente == despues or (siguiente == antes
                                            and posicion == despues):
                    continue
                carga = capacidad if siguiente in recargas else bateria - 1
                if carga > 0:
                    yield siguiente, fase_nueva, carga

        inicial = (self.inicio, 0, capacidad)
        alcanzados, pendientes = {inicial}, deque([inicial])
        anteriores = {}
        while pendientes:
            nodo = pendientes.popleft()
            for siguiente in sucesores(nodo):
                anteriores.setdefault(siguiente, []).append(nodo)
                if siguiente not in alcanzados:
                    alcanzados.add(siguiente)
                    pendientes.append(siguiente)
        regreso = {n for n in alcanzados if n[0] in recargas}
        if not any(n[0] == self.salida for n in regreso):
            return False
        pendientes = deque(regreso)
        while pendientes:
            nodo = pendientes.popleft()
            for anterior in anteriores.get(nodo, ()):
                if anterior not in regreso:
                    regreso.add(anterior)
                    pendientes.append(anterior)
        seguras = {posicion for posicion, _, _ in regreso}
        return seguras.issuperset(self.casillas_limpiables)

    def _trazar_ruta_enemigo(self):
        """Camino fijo de `pasos_enemigo` pasos que se recorre ida y vuelta.

        Empieza en `inicio_enemigo` (o en una casilla al azar), nunca pisa
        las recargas y respeta las paredes. Si no cabe un camino tan largo,
        usa el más largo posible desde esa casilla.
        """
        libres = set(self.casillas_limpiables) - self.recargas

        def vecinos_de(posicion):
            return [(posicion[0] + df, posicion[1] + dc) for df, dc in ACCIONES
                    if (posicion[0] + df, posicion[1] + dc) in libres
                    and arista(posicion, (posicion[0] + df, posicion[1] + dc))
                    not in self.distribucion[0]]

        if self.inicio_enemigo:
            if self.inicio_enemigo not in libres:
                raise ValueError(
                    "El enemigo debe empezar en una casilla transitable que "
                    "no sea el inicio ni el fin.")
            inicio = self.inicio_enemigo
        else:
            # Al azar se prefieren cruces lejos de las estaciones.
            alejadas = [p for p in libres
                        if min(abs(p[0] - r[0]) + abs(p[1] - r[1])
                               for r in self.recargas) >= 2
                        and len(vecinos_de(p)) >= 3]
            candidatas = alejadas or list(libres)
            if not candidatas:
                return []
            inicio = random.choice(candidatas)

        # Búsqueda en profundidad aleatoria de un camino simple de N pasos.
        objetivo = self.pasos_enemigo
        mejor, presupuesto = [inicio], [5000]

        def extender(camino):
            nonlocal mejor
            if len(camino) > len(mejor):
                mejor = list(camino)
            if len(camino) - 1 == objetivo or presupuesto[0] <= 0:
                return len(camino) - 1 == objetivo
            presupuesto[0] -= 1
            vecinos = [v for v in vecinos_de(camino[-1]) if v not in camino]
            random.shuffle(vecinos)
            for vecino in vecinos:
                camino.append(vecino)
                if extender(camino):
                    return True
                camino.pop()
            return False

        extender([inicio])
        # Ida y vuelta: inicio → … → extremo → … → (antes del inicio).
        return mejor + mejor[-2:0:-1]

    def clonar(self):
        """Copia las reglas conservando exactamente la patrulla del enemigo."""
        return Laberinto(
            self.tesoro_obligatorio, self.distribucion,
            filas=self.filas, columnas=self.columnas,
            inicio=self.inicio, salida=self.salida, modo=self.modo,
            penalizaciones=self.penalizaciones,
            pasos_enemigo=self.pasos_enemigo,
            ruta_enemigo=self.ruta_enemigo, objetivo=self.objetivo,
            inicio_enemigo=self.inicio_enemigo, bateria=self._bateria)

    def _validar_distribucion(self):
        paredes, tesoros, lodo, obstaculos = self.distribucion
        if self.inicio in obstaculos or self.salida in obstaculos:
            raise ValueError("El inicio y el fin no pueden ser obstáculos.")
        ocupadas = set(tesoros) | lodo | obstaculos
        if any(not self._dentro(casilla) for casilla in ocupadas):
            raise ValueError("La distribución contiene casillas fuera de rango.")
        if set(tesoros) & lodo or set(tesoros) & obstaculos or lodo & obstaculos:
            raise ValueError("Una casilla no puede tener dos significados.")
        alcanzables = self._alcanzables(paredes, obstaculos)
        if self.salida not in alcanzables:
            raise ValueError("No existe un camino entre el inicio y el fin.")
        libres = self.filas * self.columnas - len(obstaculos)
        if len(alcanzables) != libres:
            raise ValueError(
                "Todas las casillas transitables deben estar conectadas al inicio.")
        if len(tesoros) > 8:
            raise ValueError("Se permiten como máximo 8 tesoros.")

    def reiniciar(self):
        self.paredes, tesoros, self.lodo, self.obstaculos = self.distribucion
        self.tesoros = list(tesoros)
        self.tesoros_recogidos = set()
        self.posicion = self.inicio
        self.casillas_visitadas = {self.inicio}
        # Casillas del orden de limpieza ya atendidas (el inicio es la 1.ª).
        self.limpiadas = 1 if self.objetivo == "limpieza" else 0
        self.bateria = self.capacidad_bateria
        self.indice_enemigo = 0
        self.puntuacion = self.pasos = 0
        self.terminado = False
        self.resultado = None
        return self.estado

    @property
    def casilla_objetivo(self):
        """Siguiente casilla por limpiar (o la salida cuando ya no quedan)."""
        if self.objetivo != "limpieza":
            return None
        if self.limpiadas < len(self.orden_limpieza):
            return self.orden_limpieza[self.limpiadas]
        return self.salida

    @property
    def dimensiones(self):
        """Tamaño de cada componente del estado, en el mismo orden.

        El progreso va primero: solo puede crecer, lo que permite resolver
        la ecuación de Bellman por capas (de la última a la primera).
        """
        if self.objetivo == "limpieza":
            progreso = len(self.orden_limpieza) + 1
        else:
            progreso = 1 << len(self.tesoros)
        dimensiones = [progreso, self.filas * self.columnas]
        if self.usa_bateria:
            dimensiones.append(self.capacidad_bateria + 1)
        if self.usa_enemigo:
            dimensiones.append(max(1, len(self.ruta_enemigo)))
        return tuple(dimensiones)

    @property
    def estado(self):
        """Estado de Bellman y de la tabla Q: toda la información necesaria.

        - progreso: tesoros que se poseen (máscara de bits) en el modo
          laberinto, o cuántas casillas del orden de limpieza van limpias;
        - posición del agente;
        - batería restante (modos batería y enemigo);
        - fase de la patrulla del enemigo (modo enemigo).
        """
        if self.objetivo == "limpieza":
            progreso = self.limpiadas
        else:
            progreso = sum(1 << i for i, t in enumerate(self.tesoros)
                           if t in self.tesoros_recogidos)
        estado = [progreso, self.posicion[0] * self.columnas + self.posicion[1]]
        if self.usa_bateria:
            estado.append(max(0, self.bateria))
        if self.usa_enemigo:
            estado.append(self.indice_enemigo if self.ruta_enemigo else 0)
        return tuple(estado)

    @property
    def posicion_enemigo(self):
        if not self.ruta_enemigo:
            return None
        return self.ruta_enemigo[self.indice_enemigo]

    @property
    def limpio_todo(self):
        return self.limpiadas >= len(self.orden_limpieza)

    def acciones_validas(self):
        validas = []
        for accion, (df, dc) in enumerate(ACCIONES):
            siguiente = self.posicion[0] + df, self.posicion[1] + dc
            if (self._dentro(siguiente) and siguiente not in self.obstaculos
                    and arista(self.posicion, siguiente) not in self.paredes):
                validas.append(accion)
        return validas or list(range(4))

    def mover(self, accion):
        """Mueve el agente y devuelve estado, recompensa y finalización."""
        if self.terminado:
            return self.estado, 0, True

        posicion_anterior = self.posicion
        enemigo_anterior = self.posicion_enemigo
        df, dc = ACCIONES[accion]
        siguiente = self.posicion[0] + df, self.posicion[1] + dc
        self.pasos += 1
        bloqueado = (not self._dentro(siguiente) or siguiente in self.obstaculos
                     or arista(self.posicion, siguiente) in self.paredes)

        if bloqueado:
            recompensa = self.penalizaciones["obstaculo"]
        elif self.objetivo == "tesoro":
            # Cada acción recibe una sola recompensa (no se suman).
            self.posicion = siguiente
            self.casillas_visitadas.add(siguiente)
            if siguiente in self.tesoros and siguiente not in self.tesoros_recogidos:
                self.tesoros_recogidos.add(siguiente)
                recompensa = self.penalizaciones["tesoro"]
            elif (siguiente == self.salida
                  and len(self.tesoros_recogidos) == len(self.tesoros)):
                recompensa = self.penalizaciones["salida"]
                self.terminado, self.resultado = True, "salida"
            elif siguiente in self.lodo:
                recompensa = self.penalizaciones["lodo"]
            else:
                recompensa = self.penalizaciones["paso"]
        else:
            self.posicion = siguiente
            self.casillas_visitadas.add(siguiente)
            recompensa = (self.penalizaciones["lodo"] if siguiente in self.lodo
                          else self.penalizaciones["paso"])
            if siguiente == self.casilla_objetivo and not self.limpio_todo:
                # Se limpia la siguiente casilla del orden (y su tesoro).
                self.limpiadas += 1
                recompensa += self.penalizaciones["limpiar"]
                if siguiente in self.tesoros:
                    self.tesoros_recogidos.add(siguiente)
                    recompensa += self.penalizaciones["tesoro"]

        if self.usa_bateria:
            self.bateria -= 1
            if self.posicion in self.recargas:
                self.bateria = self.capacidad_bateria

        if self.usa_enemigo and self.ruta_enemigo:
            self.indice_enemigo = ((self.indice_enemigo + 1)
                                   % len(self.ruta_enemigo))
            colision = (self.posicion == self.posicion_enemigo
                        or (self.posicion == enemigo_anterior
                            and posicion_anterior == self.posicion_enemigo))
            if colision:
                recompensa += self.penalizaciones["enemigo"]
                self.terminado, self.resultado = True, "enemigo"

        # Limpiar todo el orden implica haber recogido todos los tesoros.
        if (not self.terminado and self.objetivo == "limpieza"
                and self.posicion == self.salida and self.limpio_todo):
            recompensa += self.penalizaciones["salida"]
            self.terminado, self.resultado = True, "salida"

        if not self.terminado and self.usa_bateria and self.bateria <= 0:
            recompensa += self.penalizaciones["bateria"]
            self.terminado, self.resultado = True, "bateria"

        self.puntuacion += recompensa
        return self.estado, recompensa, self.terminado
