"""Reglas, generación e importación de laberintos."""
from collections import deque
import random

TAMANO, CANTIDAD_LODO, CANTIDAD_OBSTACULOS = 11, 20, 20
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
    "bateria": -40,
    "enemigo": -100,
    "salida": 100,
    "tesoro": 50,
}


def arista(origen, destino):
    """Representa una conexión sin importar el orden de sus casillas."""
    return tuple(sorted((origen, destino)))


class Laberinto:
    def __init__(self, tesoro_obligatorio=False, distribucion=None, *,
                 filas=TAMANO, columnas=TAMANO, inicio=None, salida=None,
                 cantidad_obstaculos=CANTIDAD_OBSTACULOS,
                 cantidad_lodo=CANTIDAD_LODO,
                 cantidad_tesoros=None, modo="ruta", penalizaciones=None,
                 pasos_enemigo=1, ruta_enemigo=None, objetivo=None):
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
        self.pasos_enemigo = max(2, int(pasos_enemigo))
        self.filas, self.columnas = filas, columnas
        self.inicio = inicio or (0, 0)
        self.salida = salida or (filas - 1, columnas - 1)
        if self.inicio == self.salida:
            raise ValueError("El inicio y el fin deben ser diferentes.")
        if not self._dentro(self.inicio) or not self._dentro(self.salida):
            raise ValueError("El inicio o el fin están fuera del laberinto.")

        if distribucion is None:
            self.distribucion = self._generar(
                cantidad_obstaculos, cantidad_lodo, cantidad_tesoros)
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
        self._capacidad = self._calcular_capacidad(paredes, obstaculos)
        self.casillas_limpiables = sorted(self._alcanzables(paredes, obstaculos))
        self._indice_limpieza = {
            casilla: indice
            for indice, casilla in enumerate(self.casillas_limpiables)
        }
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
        return getattr(self, "_capacidad", None) or self.filas + self.columnas

    def _calcular_capacidad(self, paredes, obstaculos):
        """Batería suficiente para ir y volver a la casilla más lejana.

        Sin paredes basta filas + columnas; en laberintos con pasillos la
        distancia real a una recarga puede ser mucho mayor.
        """
        base = self.filas + self.columnas
        if not paredes:
            return base
        distancias = {r: 0 for r in self.recargas}
        pendientes = deque(self.recargas)
        while pendientes:
            casilla = pendientes.popleft()
            for df, dc in ACCIONES:
                vecino = casilla[0] + df, casilla[1] + dc
                if (self._dentro(vecino) and vecino not in obstaculos
                        and vecino not in distancias
                        and arista(casilla, vecino) not in paredes):
                    distancias[vecino] = distancias[casilla] + 1
                    pendientes.append(vecino)
        return max(base, 2 * max(distancias.values()))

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

    def _generar_laberinto(self, cantidad_lodo, cantidad_tesoros):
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
        # Un ~10 % de paredes extra abiertas da rutas alternativas (lodo vs.
        # rodeo), que es donde las recompensas cambian la decisión.
        paredes = set(cerradas[len(todas) // 10:])
        casillas = [(f, c) for f in range(self.filas)
                    for c in range(self.columnas)
                    if (f, c) not in (self.inicio, self.salida)]
        if cantidad_lodo + cantidad_tesoros > len(casillas):
            raise ValueError("Hay más lodo y tesoros que casillas disponibles.")
        tesoros = random.sample(casillas, cantidad_tesoros)
        libres = [c for c in casillas if c not in tesoros]
        lodo = set(random.sample(libres, cantidad_lodo))
        return paredes, tesoros, lodo, set()

    def _generar(self, cantidad_obstaculos, cantidad_lodo, cantidad_tesoros):
        """Genera obstáculos por celda y reserva un camino hasta la salida."""
        cantidad_tesoros = 2 if cantidad_tesoros is None else cantidad_tesoros
        if self.modo == "laberinto":
            if cantidad_lodo < 0 or not 0 <= cantidad_tesoros <= 8:
                raise ValueError("Cantidades de lodo o tesoros no válidas.")
            return self._generar_laberinto(cantidad_lodo, cantidad_tesoros)
        if cantidad_obstaculos < 0 or cantidad_lodo < 0 or cantidad_tesoros < 0:
            raise ValueError("Las cantidades no pueden ser negativas.")
        if cantidad_tesoros > 8:
            raise ValueError("Se permiten como máximo 8 tesoros.")

        # El camino monotónico garantiza conectividad sin imponer paredes entre
        # casillas. El resto de las celdas puede convertirse en obstáculo.
        df = 1 if self.salida[0] >= self.inicio[0] else -1
        dc = 1 if self.salida[1] >= self.inicio[1] else -1
        movimientos = ([(df, 0)] * abs(self.salida[0] - self.inicio[0])
                       + [(0, dc)] * abs(self.salida[1] - self.inicio[1]))
        random.shuffle(movimientos)
        camino, actual = {self.inicio}, self.inicio
        for paso_fila, paso_columna in movimientos:
            actual = actual[0] + paso_fila, actual[1] + paso_columna
            camino.add(actual)

        reservadas = camino
        candidatas = [(f, c) for f in range(self.filas)
                      for c in range(self.columnas) if (f, c) not in reservadas]
        maximo_obstaculos = min(
            len(candidatas),
            self.filas * self.columnas - 2 - cantidad_lodo - cantidad_tesoros)
        if cantidad_obstaculos > maximo_obstaculos:
            raise ValueError(
                f"Se permiten como máximo {maximo_obstaculos} obstáculos "
                "con estos parámetros.")
        # Se evita crear bolsas libres aisladas: un robot limpiador debe poder
        # alcanzar todas las casillas que aparecen como transitables.
        obstaculos = set()

        def distancias(origen, bloqueadas):
            valores, pendientes = {origen: 0}, deque([origen])
            while pendientes:
                posicion = pendientes.popleft()
                for paso_fila, paso_columna in ACCIONES:
                    vecino = (posicion[0] + paso_fila,
                               posicion[1] + paso_columna)
                    if (self._dentro(vecino) and vecino not in bloqueadas
                            and vecino not in valores):
                        valores[vecino] = valores[posicion] + 1
                        pendientes.append(vecino)
            return valores

        for _ in range(500):
            propuesta = set(random.sample(candidatas, cantidad_obstaculos))
            libres_esperadas = self.filas * self.columnas - len(propuesta)
            desde_inicio = distancias(self.inicio, propuesta)
            if len(desde_inicio) != libres_esperadas:
                continue
            if self.usa_bateria:
                desde_salida = distancias(self.salida, propuesta)
                capacidad = self.capacidad_bateria
                atendibles = all(
                    min(2 * desde_inicio[p], 2 * desde_salida[p],
                        desde_inicio[p] + desde_salida[p]) <= capacidad
                    for p in desde_inicio)
                if not atendibles:
                    continue
            obstaculos = propuesta
            break
        if cantidad_obstaculos and not obstaculos:
            raise ValueError("No se pudo generar una distribución conectada; "
                             "reduce la cantidad de obstáculos.")

        casillas = [(f, c) for f in range(self.filas)
                    for c in range(self.columnas)
                    if (f, c) not in obstaculos
                    and (f, c) not in (self.inicio, self.salida)]
        if cantidad_lodo + cantidad_tesoros > len(casillas):
            raise ValueError("Hay más lodo y tesoros que casillas disponibles.")
        tesoros = random.sample(casillas, cantidad_tesoros)
        libres = [casilla for casilla in casillas if casilla not in tesoros]
        lodo = set(random.sample(libres, cantidad_lodo))
        return set(), tesoros, lodo, obstaculos

    def _crear_ruta_enemigo(self):
        """Crea un bucle cerrado con exactamente la longitud solicitada."""
        libres = set(self.casillas_limpiables)

        def vecinos_de(posicion, universo=libres):
            return [
                (posicion[0] + df, posicion[1] + dc)
                for df, dc in ACCIONES
                if ((posicion[0] + df, posicion[1] + dc) in universo
                    and arista(posicion, (posicion[0] + df,
                                          posicion[1] + dc))
                    not in self.distribucion[0])
            ]

        # La patrulla se mantiene lejos de las estaciones y de pasillos de una
        # sola salida para no bloquear permanentemente la limpieza.
        alejadas = {
            p for p in libres
            if p not in self.recargas
            and min(abs(p[0] - r[0]) + abs(p[1] - r[1])
                    for r in self.recargas) >= 2
            and len(vecinos_de(p)) >= 3
        }
        candidatas = list(alejadas or (libres - self.recargas))
        if not candidatas:
            return []
        inicio = random.choice(candidatas)
        longitud = self.pasos_enemigo
        if longitud == 1:
            return [inicio]

        # Un camino de ida y vuelta siempre cierra el bucle. Para longitudes
        # impares se añade una pausa en el origen, necesaria en una cuadrícula
        # bipartita donde no existen ciclos impares sin espera.
        profundidad = longitud // 2
        ida = [inicio]
        actual = inicio
        for _ in range(profundidad):
            vecinos = vecinos_de(actual, alejadas or libres)
            if not vecinos:
                break
            preferidos = [v for v in vecinos if v not in ida]
            actual = random.choice(preferidos or vecinos)
            ida.append(actual)
        if len(ida) == 1:
            return [inicio] * longitud
        ruta = ida + ida[-2:0:-1]
        if longitud % 2:
            ruta.append(inicio)
        while len(ruta) < longitud:
            ruta.insert(-1 if len(ruta) > 1 else 0, ruta[-1])
        ruta = ruta[:longitud]
        return ruta

    def clonar(self):
        """Copia las reglas conservando exactamente la patrulla del enemigo."""
        return Laberinto(
            self.tesoro_obligatorio, self.distribucion,
            filas=self.filas, columnas=self.columnas,
            inicio=self.inicio, salida=self.salida, modo=self.modo,
            penalizaciones=self.penalizaciones,
            pasos_enemigo=self.pasos_enemigo,
            ruta_enemigo=self.ruta_enemigo, objetivo=self.objetivo)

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
        self.bateria = self.capacidad_bateria
        self.indice_enemigo = 0
        self.puntuacion = self.pasos = 0
        self.terminado = False
        self.resultado = None
        return self.estado

    @property
    def estado(self):
        mascara = sum(1 << indice for indice, tesoro in enumerate(self.tesoros)
                      if tesoro in self.tesoros_recogidos)
        fila, columna = self.posicion
        posicion = mascara * self.filas * self.columnas + fila * self.columnas + columna
        limpieza = sum(1 << self._indice_limpieza[casilla]
                        for casilla in self.casillas_visitadas)
        if self.modo in ("ruta", "laberinto"):
            return posicion, limpieza
        if self.modo == "bateria":
            return posicion, limpieza, self.bateria
        return posicion, limpieza, self.bateria, self.indice_enemigo

    @property
    def cantidad_estados(self):
        cantidad = (self.filas * self.columnas * (1 << len(self.tesoros))
                    * (1 << len(self.casillas_limpiables)))
        if self.usa_bateria:
            cantidad *= self.capacidad_bateria + 1
        if self.usa_enemigo:
            cantidad *= max(1, len(self.ruta_enemigo))
        return cantidad

    @property
    def estado_aprendizaje(self):
        """Abstracción compacta para que Q-Learning no guarde 2^N máscaras."""
        posicion = self.posicion[0] * self.columnas + self.posicion[1]
        limpiadas = len(self.casillas_visitadas)
        if self.objetivo == "tesoro":
            # Lo relevante es qué tesoros ya se recogieron, no la cobertura.
            limpiadas = sum(1 << i for i, t in enumerate(self.tesoros)
                            if t in self.tesoros_recogidos)
        if self.modo in ("ruta", "laberinto"):
            return posicion, limpiadas
        if self.modo == "bateria":
            return posicion, limpiadas, self.bateria
        return posicion, limpiadas, self.bateria, self.indice_enemigo

    @property
    def posicion_enemigo(self):
        if not self.ruta_enemigo:
            return None
        return self.ruta_enemigo[self.indice_enemigo]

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
            if siguiente in self.tesoros and siguiente not in self.tesoros_recogidos:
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

        recogio_todos = len(self.tesoros_recogidos) == len(self.tesoros)
        limpio_todo = len(self.casillas_visitadas) == len(self.casillas_limpiables)
        if (not self.terminado and self.objetivo == "limpieza"
                and self.posicion == self.salida
                and limpio_todo
                and (not self.tesoro_obligatorio or recogio_todos)):
            recompensa += self.penalizaciones["salida"]
            self.terminado, self.resultado = True, "salida"

        if not self.terminado and self.usa_bateria and self.bateria <= 0:
            recompensa += self.penalizaciones["bateria"]
            self.terminado, self.resultado = True, "bateria"

        self.puntuacion += recompensa
        return self.estado, recompensa, self.terminado
