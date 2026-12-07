# entorno del laberinto: generación, importación, reglas y estado
from collections import deque
import heapq
import random

# arriba, abajo, izquierda, derecha
ACCIONES = ((-1, 0), (1, 0), (0, -1), (0, 1))
MODOS = ("ruta", "bateria", "enemigo", "laberinto")
TAMANO = 11
# sin ciclos el enemigo puede bloquear un pasillo único
MINIMO_ATAJOS_ENEMIGO = 5
RECOMPENSAS = {
    "paso": -1,
    "obstaculo": -10,
    "lodo": -2,
    "bateria": -200,
    "enemigo": -200,
    "salida": 100,
    "tesoro": 50,
    # premio por alcanzar el siguiente objetivo del orden de limpieza
    "objetivo": 10,
}
# premios del modo laberinto cuando el mapa no trae otros
RECOMPENSAS_LABERINTO = {"tesoro": 10, "salida": 0}


def arista(origen, destino):
    # una pared se guarda igual sin importar el orden de sus casillas
    return tuple(sorted((origen, destino)))


class Laberinto:
    def __init__(self, distribucion=None, *, modo="ruta", filas=TAMANO,
                 columnas=TAMANO, inicio=None, salida=None, aperturas=80,
                 cantidad_lodo=0, cantidad_tesoros=0, recompensas=None,
                 tesoro_obligatorio=True, pasos_enemigo=6, ruta_enemigo=None,
                 bateria=None, ajustar_bateria=False):
        if not 2 <= filas <= 20 or not 2 <= columnas <= 20:
            raise ValueError("El laberinto debe medir entre 2×2 y 20×20.")
        if modo not in MODOS:
            raise ValueError(f"Modo no válido: {modo}.")
        self.modo = modo
        # el modo laberinto busca tesoros y meta; los demás limpian el tablero
        self.objetivo = "tesoro" if modo == "laberinto" else "limpieza"
        self.tesoro_obligatorio = tesoro_obligatorio
        self.recompensas = {**RECOMPENSAS, **(recompensas or {})}
        self.pasos_enemigo = max(1, int(pasos_enemigo))
        self._bateria = bateria
        self.filas, self.columnas = filas, columnas
        self.inicio = tuple(inicio) if inicio else (0, 0)
        self.salida = tuple(salida) if salida else (filas - 1, columnas - 1)
        if self.inicio == self.salida:
            raise ValueError("El inicio y el fin deben ser diferentes.")
        if not self._dentro(self.inicio) or not self._dentro(self.salida):
            raise ValueError("El inicio o el fin están fuera del laberinto.")

        if distribucion is None:
            self._generar(aperturas, cantidad_lodo, cantidad_tesoros)
        else:
            self._usar_distribucion(distribucion)
        # las paredes ya no cambian: las distancias se pueden guardar
        self._distancias = {}

        alcanzables = self._alcanzables()
        if self.usa_bateria:
            if ajustar_bateria:
                self._bateria = self._bateria_minima(alcanzables)
            distancia = self.distancias(self.inicio).get(self.salida)
            if distancia is None or distancia > self.capacidad_bateria:
                raise ValueError(
                    f"con batería {self.capacidad_bateria} no se llega del "
                    f"inicio al fin ({distancia} pasos).")
            # solo se limpia una casilla si cabe el viaje recarga → casilla → recarga
            costo = self._costo_viaje()
            limpiables = {c for c in alcanzables
                          if costo[c] <= self.capacidad_bateria}
        else:
            limpiables = alcanzables
        self.casillas_limpiables = sorted(limpiables)
        self.fuera_de_alcance = len(alcanzables) - len(limpiables)

        self.ruta_enemigo = list(ruta_enemigo or [])
        if self.usa_enemigo and not self.ruta_enemigo:
            self.ruta_enemigo = self._crear_ruta_enemigo()
        self.objetivos = (self._ordenar_objetivos()
                          if self.objetivo == "limpieza" else [])
        self.reiniciar()

    @classmethod
    def desde_cuadricula(cls, cuadricula, mapeo, paredes=(), **configuracion):
        # construye el laberinto desde una matriz de símbolos y su significado
        filas = len(cuadricula)
        columnas = len(cuadricula[0]) if filas else 0
        if filas < 2 or columnas < 2 or any(len(f) != columnas for f in cuadricula):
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
        # en un mapa cargado la batería sube hasta lo mínimo que lo hace resoluble
        configuracion.setdefault("ajustar_bateria", True)
        distribucion = (paredes, posiciones["tesoro"], set(posiciones["lodo"]),
                        set(posiciones["obstaculo"]))
        return cls(distribucion, filas=filas, columnas=columnas,
                   inicio=posiciones["inicio"][0], salida=posiciones["fin"][0],
                   **configuracion)

    def clonar(self):
        # copia con las mismas reglas y la misma patrulla (para entrenar aparte)
        return Laberinto(
            self.distribucion, modo=self.modo, filas=self.filas,
            columnas=self.columnas, inicio=self.inicio, salida=self.salida,
            recompensas=self.recompensas,
            tesoro_obligatorio=self.tesoro_obligatorio,
            pasos_enemigo=self.pasos_enemigo, ruta_enemigo=self.ruta_enemigo,
            bateria=self._bateria)

    # ---------- propiedades del tablero ----------

    @property
    def distribucion(self):
        return self.paredes, list(self.tesoros), self.lodo, self.obstaculos

    @property
    def recargas(self):
        return {self.inicio, self.salida}

    @property
    def capacidad_bateria(self):
        # filas + columnas, o la mínima de un mapa cargado si esa no alcanza
        return self._bateria or self.filas + self.columnas

    @property
    def usa_bateria(self):
        return self.modo in ("bateria", "enemigo")

    @property
    def usa_enemigo(self):
        return self.modo == "enemigo"

    def _dentro(self, casilla):
        return 0 <= casilla[0] < self.filas and 0 <= casilla[1] < self.columnas

    def transitable(self, origen, destino):
        # se puede pasar si el destino existe, no es obstáculo y no hay pared
        return (self._dentro(destino) and destino not in self.obstaculos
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
        # distancias desde una casilla, calculadas una sola vez
        if casilla not in self._distancias:
            self._distancias[casilla] = self._bfs([casilla])
        return self._distancias[casilla]

    def _alcanzables(self):
        return set(self._bfs([self.inicio]))

    def _costo_viaje(self):
        # pasos de ir y volver a la recarga más cercana para cada casilla
        cercania = self._bfs(list(self.recargas))
        infinito = float("inf")
        return {(f, c): 2 * cercania.get((f, c), infinito)
                for f in range(self.filas) for c in range(self.columnas)}

    def _bateria_minima(self, alcanzables):
        costo = self._costo_viaje()
        necesaria = max([self.distancias(self.inicio).get(self.salida, 0)]
                        + [costo[c] for c in alcanzables])
        return max(self.filas + self.columnas, necesaria)

    # ---------- generación e importación ----------

    def _generar(self, aperturas, cantidad_lodo, cantidad_tesoros):
        if cantidad_lodo < 0 or not 0 <= cantidad_tesoros <= 8:
            raise ValueError("Cantidades de lodo o tesoros no válidas.")
        if not 0 <= aperturas <= 100:
            raise ValueError("Los atajos deben estar entre 0 y 100 %.")
        if self.usa_enemigo:
            aperturas = max(aperturas, MINIMO_ATAJOS_ENEMIGO)
        self.obstaculos = set()
        self.paredes = self._paredes_aleatorias(aperturas)
        if self.usa_bateria:
            self._acercar_recargas()
        casillas = [(f, c) for f in range(self.filas) for c in range(self.columnas)
                    if (f, c) not in self.recargas]
        if cantidad_lodo + cantidad_tesoros > len(casillas):
            raise ValueError("Hay más lodo y tesoros que casillas disponibles.")
        self.tesoros = random.sample(casillas, cantidad_tesoros)
        libres = [c for c in casillas if c not in self.tesoros]
        self.lodo = set(random.sample(libres, cantidad_lodo))

    def _paredes_aleatorias(self, aperturas):
        # árbol en profundidad (un camino entre cada par) y luego se abren atajos
        todas = {arista((f, c), (f + df, c + dc))
                 for f in range(self.filas) for c in range(self.columnas)
                 for df, dc in ((1, 0), (0, 1))
                 if f + df < self.filas and c + dc < self.columnas}
        abiertas, visitadas, pila = set(), {self.inicio}, [self.inicio]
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
        # el porcentaje de atajos es la parte de las paredes restantes que se quita
        return set(cerradas[len(cerradas) * aperturas // 100:])

    def _abrir_camino_directo(self, origen, destino):
        # quita paredes en un camino monotónico (largo = distancia manhattan)
        df = 1 if destino[0] >= origen[0] else -1
        dc = 1 if destino[1] >= origen[1] else -1
        movimientos = ([(df, 0)] * abs(destino[0] - origen[0])
                       + [(0, dc)] * abs(destino[1] - origen[1]))
        random.shuffle(movimientos)
        actual = origen
        for paso in movimientos:
            siguiente = actual[0] + paso[0], actual[1] + paso[1]
            self.paredes.discard(arista(actual, siguiente))
            actual = siguiente

    def _acercar_recargas(self):
        # abre paredes hasta que inicio → fin y cada ida y vuelta quepan en la batería
        capacidad = self.capacidad_bateria
        self._abrir_camino_directo(self.inicio, self.salida)
        imposibles = set()
        while True:
            costo = self._costo_viaje()
            lejanas = [c for c, v in costo.items()
                       if v > capacidad and c not in imposibles]
            if not lejanas:
                return
            lejana = max(lejanas, key=costo.get)
            cercana = min(self.recargas, key=lambda r: abs(r[0] - lejana[0])
                          + abs(r[1] - lejana[1]))
            self._abrir_camino_directo(lejana, cercana)
            if self._costo_viaje()[lejana] > capacidad:
                imposibles.add(lejana)

    def _usar_distribucion(self, distribucion):
        if len(distribucion) == 3:
            distribucion = (*distribucion, set())
        paredes, tesoros, lodo, obstaculos = distribucion
        # inicio y fin siempre quedan libres (son las recargas)
        self.paredes = set(paredes)
        self.tesoros = list(tesoros)
        self.lodo = set(lodo) - self.recargas
        self.obstaculos = set(obstaculos) - self.recargas
        ocupadas = set(self.tesoros) | self.lodo | self.obstaculos
        if any(not self._dentro(casilla) for casilla in ocupadas):
            raise ValueError("La distribución contiene casillas fuera de rango.")
        if (set(self.tesoros) & self.lodo or set(self.tesoros) & self.obstaculos
                or self.lodo & self.obstaculos):
            raise ValueError("Una casilla no puede tener dos significados.")
        if len(self.tesoros) > 8:
            raise ValueError("Se permiten como máximo 8 tesoros.")
        alcanzables = set(self._bfs([self.inicio]))
        if self.salida not in alcanzables:
            raise ValueError("No existe un camino entre el inicio y el fin.")
        if len(alcanzables) != self.filas * self.columnas - len(self.obstaculos):
            raise ValueError(
                "Todas las casillas transitables deben estar conectadas al inicio.")

    # ---------- orden de limpieza ----------

    def _recorrido_profundidad(self):
        # orden en profundidad desde el inicio: cada casilla suele ser vecina de la anterior
        limpiables = set(self.casillas_limpiables)
        orden, visitadas, pila = [], set(), [self.inicio]
        while pila:
            casilla = pila.pop()
            if casilla in visitadas:
                continue
            visitadas.add(casilla)
            orden.append(casilla)
            for vecino in reversed(self.vecinos(casilla)):
                if vecino in limpiables and vecino not in visitadas:
                    pila.append(vecino)
        # casillas a las que solo se llega cruzando otras no limpiables
        return orden + [c for c in self.casillas_limpiables if c not in visitadas]

    def _ordenar_objetivos(self):
        # lista de objetivos: el recorrido de limpieza con paradas de recarga intercaladas
        if not self.usa_bateria:
            return self._recorrido_profundidad()
        capacidad = self.capacidad_bateria
        # reserva de batería para los pasos de más que da la exploración
        margen = capacidad // 8
        cercania = self._bfs(list(self.recargas))
        # costo de volver a la recarga más cercana y de ir entre casillas (con espera)
        regreso = self._costos(list(self.recargas), hacia_origen=True)
        costos_ida = {}

        def ida_desde(origen):
            if origen not in costos_ida:
                costos_ida[origen] = self._costos([origen])
            return costos_ida[origen]

        objetivos, actual, carga = [self.inicio], self.inicio, capacidad
        pendientes = set(self.casillas_limpiables) - {self.inicio}
        while pendientes:
            # la casilla pendiente más cercana que deje volver con reserva (en empate, la más alejada)
            costos = ida_desde(actual)
            posibles = [c for c in pendientes
                        if carga - costos[c] - regreso[c] >= margen]
            casilla = min(posibles or pendientes,
                          key=lambda c: (costos[c], -cercania[c], c))
            pendientes.discard(casilla)
            ida = costos[casilla]
            sobra = carga - ida - regreso[casilla]
            lleno = actual in self.recargas and carga == capacidad
            if sobra < margen and not (lleno and sobra >= 0):
                # recargas desde las que la casilla cabe en una batería llena
                validas = [r for r in self.recargas
                           if capacidad - self.distancias(r)[casilla]
                           - cercania[casilla] >= 0]
                alcanzables = [r for r in validas
                               if self.distancias(actual)[r] <= carga]
                if not alcanzables:
                    # primero a la recarga más cercana y desde ahí a una válida
                    cercana = min(self.recargas,
                                  key=lambda r: self.distancias(actual)[r])
                    objetivos.append(cercana)
                    actual, alcanzables = cercana, validas
                recarga = min(alcanzables, key=lambda r: self.distancias(actual)[r]
                              + self.distancias(r)[casilla])
                if recarga != actual:
                    objetivos.append(recarga)
                actual, carga = recarga, capacidad
                ida = ida_desde(actual)[casilla]
            carga = capacidad if casilla in self.recargas else carga - ida
            actual = casilla
            objetivos.append(casilla)
        return objetivos

    def _costos(self, origenes, hacia_origen=False):
        # pasos estimados contando la espera: entrar a la patrulla del enemigo cuesta media vuelta más
        espera = len(self.ruta_enemigo) // 2
        patrulla = set(self.ruta_enemigo)
        costos = {origen: 0 for origen in origenes}
        cola = [(0, origen) for origen in origenes]
        while cola:
            costo, casilla = heapq.heappop(cola)
            if costo > costos[casilla]:
                continue
            for vecino in self.vecinos(casilla):
                # la casilla en la que se entra depende del sentido del recorrido
                entrada = casilla if hacia_origen else vecino
                nuevo = costo + 1 + (espera if entrada in patrulla else 0)
                if nuevo < costos.get(vecino, float("inf")):
                    costos[vecino] = nuevo
                    heapq.heappush(cola, (nuevo, vecino))
        return costos

    # ---------- enemigo ----------

    def _crear_ruta_enemigo(self, intentos=60):
        # se prueban patrullas al azar hasta que ninguna casilla quede imposible
        ruta = []
        for _ in range(intentos):
            ruta = self._patrulla_aleatoria()
            if self.patrulla_segura(ruta):
                break
        return ruta

    def _patrulla_aleatoria(self):
        # camino simple de pasos_enemigo pasos que se recorre de ida y vuelta
        libres = set(self.casillas_limpiables) - self.recargas
        if not libres:
            return []
        # se prefieren cruces alejados de las recargas
        alejadas = [p for p in libres
                    if min(abs(p[0] - r[0]) + abs(p[1] - r[1])
                           for r in self.recargas) >= 2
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

    def circuito_enemigo(self, celdas):
        # convierte las casillas elegidas en patrulla: circuito si se cierra, ida y vuelta si no
        if not celdas:
            raise ValueError("El circuito está vacío.")
        alcanzables = self._alcanzables()
        for casilla in celdas:
            if casilla in self.recargas or casilla not in alcanzables:
                raise ValueError("El enemigo no puede pisar recargas ni obstáculos.")
        for anterior, siguiente in zip(celdas, celdas[1:]):
            if siguiente not in self.vecinos(anterior):
                raise ValueError("Las casillas del circuito deben ser contiguas.")
        if len(celdas) > 2 and celdas[0] in self.vecinos(celdas[-1]):
            return list(celdas)
        return list(celdas) + list(celdas[-2:0:-1])

    def patrulla_segura(self, ruta):
        # ¿cada casilla se puede limpiar sin chocar ni agotar la batería y volver a recargar?
        if not ruta:
            return True
        largo, capacidad = len(ruta), self.capacidad_bateria

        def sucesores(nodo):
            # nodos (posición, fase, batería) a los que se llega sin perder
            posicion, fase, carga = nodo
            fase_nueva = (fase + 1) % largo
            antes, despues = ruta[fase], ruta[fase_nueva]
            for df, dc in ACCIONES:
                siguiente = posicion[0] + df, posicion[1] + dc
                if not self.transitable(posicion, siguiente):
                    siguiente = posicion
                if siguiente == despues or (siguiente == antes and posicion == despues):
                    continue
                nueva = capacidad if siguiente in self.recargas else carga - 1
                if nueva > 0:
                    yield siguiente, fase_nueva, nueva

        inicial = (self.inicio, 0, capacidad)
        alcanzados, pendientes, anteriores = {inicial}, deque([inicial]), {}
        while pendientes:
            nodo = pendientes.popleft()
            for siguiente in sucesores(nodo):
                anteriores.setdefault(siguiente, []).append(nodo)
                if siguiente not in alcanzados:
                    alcanzados.add(siguiente)
                    pendientes.append(siguiente)
        regreso = {n for n in alcanzados if n[0] in self.recargas}
        if not any(n[0] == self.salida for n in regreso):
            return False
        # hacia atrás: desde qué nodos se puede volver a una recarga
        pendientes = deque(regreso)
        while pendientes:
            nodo = pendientes.popleft()
            for anterior in anteriores.get(nodo, ()):
                if anterior not in regreso:
                    regreso.add(anterior)
                    pendientes.append(anterior)
        seguras = {posicion for posicion, _, _ in regreso}
        return seguras.issuperset(self.casillas_limpiables)

    @property
    def posicion_enemigo(self):
        return self.ruta_enemigo[self.indice_enemigo] if self.ruta_enemigo else None

    # ---------- dinámica ----------

    def reiniciar(self):
        self.posicion = self.inicio
        self.tesoros_recogidos = set()
        # objetivos alcanzados (el inicio es el primero del orden de limpieza)
        self.avance = 1 if self.objetivo == "limpieza" else 0
        self.bateria = self.capacidad_bateria
        self.indice_enemigo = 0
        self.puntuacion = self.pasos = 0
        self.terminado = False
        self.resultado = None
        return self.estado

    @property
    def completo(self):
        return self.avance >= len(self.objetivos)

    @property
    def casilla_objetivo(self):
        # siguiente objetivo del orden de limpieza (la salida cuando ya no quedan)
        if self.objetivo != "limpieza":
            return None
        return self.salida if self.completo else self.objetivos[self.avance]

    @property
    def dimensiones(self):
        # tamaño de cada componente del estado; el avance va primero porque solo crece
        avance = (len(self.objetivos) + 1 if self.objetivo == "limpieza"
                  else 1 << len(self.tesoros))
        dimensiones = [avance, self.filas * self.columnas]
        if self.usa_bateria:
            dimensiones.append(self.capacidad_bateria + 1)
        if self.usa_enemigo:
            dimensiones.append(max(1, len(self.ruta_enemigo)))
        return tuple(dimensiones)

    @property
    def estado(self):
        # (avance, posición[, batería][, fase del enemigo]): lo necesario para decidir
        if self.objetivo == "limpieza":
            avance = self.avance
        else:
            # máscara de bits con los tesoros que se poseen
            avance = sum(1 << i for i, t in enumerate(self.tesoros)
                         if t in self.tesoros_recogidos)
        estado = [avance, self.posicion[0] * self.columnas + self.posicion[1]]
        if self.usa_bateria:
            estado.append(max(0, self.bateria))
        if self.usa_enemigo:
            estado.append(self.indice_enemigo)
        return tuple(estado)

    def mover(self, accion):
        # aplica una acción y devuelve (estado nuevo, recompensa, terminado)
        if self.terminado:
            return self.estado, 0, True
        anterior, enemigo_antes = self.posicion, self.posicion_enemigo
        df, dc = ACCIONES[accion]
        siguiente = anterior[0] + df, anterior[1] + dc
        self.pasos += 1

        if not self.transitable(anterior, siguiente):
            recompensa = self.recompensas["obstaculo"]
        else:
            self.posicion = siguiente
            if self.objetivo == "tesoro":
                recompensa = self._recompensa_tesoro(siguiente)
            else:
                recompensa = self._recompensa_limpieza(anterior, siguiente)

        if self.usa_bateria:
            # cada acción gasta una unidad; pisar inicio o fin la recarga
            self.bateria -= 1
            if self.posicion in self.recargas:
                self.bateria = self.capacidad_bateria

        if self.usa_enemigo and self.ruta_enemigo:
            self.indice_enemigo = (self.indice_enemigo + 1) % len(self.ruta_enemigo)
            # choque si terminan en la misma casilla o se cruzan de frente
            if (self.posicion == self.posicion_enemigo
                    or (self.posicion == enemigo_antes
                        and anterior == self.posicion_enemigo)):
                recompensa += self.recompensas["enemigo"]
                self.terminado, self.resultado = True, "enemigo"

        if (not self.terminado and self.objetivo == "limpieza"
                and self.posicion == self.salida and self.completo):
            recompensa += self.recompensas["salida"]
            self.terminado, self.resultado = True, "salida"

        if not self.terminado and self.usa_bateria and self.bateria <= 0:
            recompensa += self.recompensas["bateria"]
            self.terminado, self.resultado = True, "bateria"

        self.puntuacion += recompensa
        return self.estado, recompensa, self.terminado

    def _recompensa_tesoro(self, casilla):
        # modo laberinto: una sola recompensa por acción
        if casilla in self.tesoros and casilla not in self.tesoros_recogidos:
            self.tesoros_recogidos.add(casilla)
            return self.recompensas["tesoro"]
        todos = len(self.tesoros_recogidos) == len(self.tesoros)
        if casilla == self.salida and (todos or not self.tesoro_obligatorio):
            self.terminado, self.resultado = True, "salida"
            return self.recompensas["salida"]
        return self.recompensas["lodo" if casilla in self.lodo else "paso"]

    def _recompensa_limpieza(self, anterior, casilla):
        # modos de limpieza: costo del paso más premio o guía hacia el objetivo
        recompensa = self.recompensas["lodo" if casilla in self.lodo else "paso"]
        objetivo = self.casilla_objetivo
        if casilla == objetivo and not self.completo:
            self.avance += 1
            recompensa += self.recompensas["objetivo"]
            if casilla in self.tesoros and casilla not in self.tesoros_recogidos:
                self.tesoros_recogidos.add(casilla)
                recompensa += self.recompensas["tesoro"]
        else:
            # +1 si se acerca al objetivo y −1 si se aleja (guía de distancia)
            distancias = self.distancias(objetivo)
            recompensa += distancias[anterior] - distancias[casilla]
        return recompensa
