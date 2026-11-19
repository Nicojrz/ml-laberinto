"""Reglas, generación e importación de laberintos."""
from collections import deque
import random

TAMANO, CANTIDAD_LODO, CANTIDAD_OBSTACULOS = 11, 20, 20
ACCIONES = ((-1, 0), (1, 0), (0, -1), (0, 1))


def arista(origen, destino):
    """Representa una conexión sin importar el orden de sus casillas."""
    return tuple(sorted((origen, destino)))


class Laberinto:
    def __init__(self, tesoro_obligatorio=False, distribucion=None, *,
                 filas=TAMANO, columnas=TAMANO, inicio=None, salida=None,
                 cantidad_obstaculos=CANTIDAD_OBSTACULOS,
                 cantidad_lodo=CANTIDAD_LODO,
                 cantidad_tesoros=None):
        if not 2 <= filas <= 20 or not 2 <= columnas <= 20:
            raise ValueError("El laberinto debe medir entre 2×2 y 20×20.")

        self.tesoro_obligatorio = tesoro_obligatorio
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
            self.distribucion = (set(paredes), list(tesoros),
                                 set(lodo), set(obstaculos))
            self._validar_distribucion()
        self.reiniciar()

    @classmethod
    def desde_cuadricula(cls, cuadricula, mapeo, tesoro_obligatorio=False):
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

        distribucion = (set(), posiciones["tesoro"], set(posiciones["lodo"]),
                        set(posiciones["obstaculo"]))
        return cls(tesoro_obligatorio, distribucion, filas=filas,
                   columnas=columnas, inicio=posiciones["inicio"][0],
                   salida=posiciones["fin"][0])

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

    def _generar(self, cantidad_obstaculos, cantidad_lodo, cantidad_tesoros):
        """Genera obstáculos por celda y reserva un camino hasta la salida."""
        cantidad_tesoros = 2 if cantidad_tesoros is None else cantidad_tesoros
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

        candidatas = [(f, c) for f in range(self.filas)
                      for c in range(self.columnas) if (f, c) not in camino]
        maximo_obstaculos = min(
            len(candidatas),
            self.filas * self.columnas - 2 - cantidad_lodo - cantidad_tesoros)
        if cantidad_obstaculos > maximo_obstaculos:
            raise ValueError(
                f"Se permiten como máximo {maximo_obstaculos} obstáculos "
                "con estos parámetros.")
        obstaculos = set(random.sample(candidatas, cantidad_obstaculos))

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

    def _validar_distribucion(self):
        paredes, tesoros, lodo, obstaculos = self.distribucion
        if self.inicio in obstaculos or self.salida in obstaculos:
            raise ValueError("El inicio y el fin no pueden ser obstáculos.")
        ocupadas = set(tesoros) | lodo | obstaculos
        if any(not self._dentro(casilla) for casilla in ocupadas):
            raise ValueError("La distribución contiene casillas fuera de rango.")
        if set(tesoros) & lodo or set(tesoros) & obstaculos or lodo & obstaculos:
            raise ValueError("Una casilla no puede tener dos significados.")
        if self.salida not in self._alcanzables(paredes, obstaculos):
            raise ValueError("No existe un camino entre el inicio y el fin.")
        if len(tesoros) > 8:
            raise ValueError("Se permiten como máximo 8 tesoros.")

    def reiniciar(self):
        self.paredes, tesoros, self.lodo, self.obstaculos = self.distribucion
        self.tesoros = list(tesoros)
        self.tesoros_recogidos = set()
        self.posicion = self.inicio
        self.puntuacion = self.pasos = 0
        self.terminado = False
        return self.estado

    @property
    def estado(self):
        mascara = sum(1 << indice for indice, tesoro in enumerate(self.tesoros)
                      if tesoro in self.tesoros_recogidos)
        fila, columna = self.posicion
        return mascara * self.filas * self.columnas + fila * self.columnas + columna

    @property
    def cantidad_estados(self):
        return self.filas * self.columnas * (1 << len(self.tesoros))

    def mover(self, accion):
        """Mueve el agente y devuelve estado, recompensa y finalización."""
        if self.terminado:
            return self.estado, 0, True

        df, dc = ACCIONES[accion]
        siguiente = self.posicion[0] + df, self.posicion[1] + dc
        self.pasos += 1
        bloqueado = (not self._dentro(siguiente) or siguiente in self.obstaculos
                     or arista(self.posicion, siguiente) in self.paredes)

        if bloqueado:
            recompensa = -10
        else:
            self.posicion = siguiente
            recompensa = -2 if siguiente in self.lodo else -1
            if siguiente in self.tesoros and siguiente not in self.tesoros_recogidos:
                self.tesoros_recogidos.add(siguiente)
                recompensa += 50
            recogio_todos = len(self.tesoros_recogidos) == len(self.tesoros)
            if siguiente == self.salida and (
                    not self.tesoro_obligatorio or recogio_todos):
                recompensa += 100
                self.terminado = True

        self.puntuacion += recompensa
        return self.estado, recompensa, self.terminado
