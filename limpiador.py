# robot limpiador: sala abierta (sin paredes, obstáculos ni lodo) con batería;
# el inicio y el fin son estaciones de recarga
from laberinto import Tablero

TAMANOS = (5, 7, 9)


class Limpiador(Tablero):
    RECOMPENSAS = {"paso": -1, "obstaculo": -10, "bateria": -200, "salida": 100,
                   # premio por alcanzar el siguiente objetivo del orden de limpieza
                   "objetivo": 10}

    def __init__(self, tamano=TAMANOS[0], recompensas=None):
        if tamano not in TAMANOS:
            raise ValueError(f"El robot limpiador usa tableros de {TAMANOS} casillas por lado.")
        super().__init__(tamano, tamano, (0, 0), (tamano - 1, tamano - 1), recompensas)
        self.tamano = tamano
        self.recargas = {self.inicio, self.salida}
        # con filas + columnas se va y vuelve de cualquier casilla a la recarga más cercana
        self.capacidad_bateria = self.filas + self.columnas
        self.objetivos = self._ordenar_objetivos()
        self.reiniciar()

    def clonar(self):
        return Limpiador(self.tamano, self.recompensas)

    def _ordenar_objetivos(self):
        # lista fija de casillas a limpiar con paradas de recarga intercaladas
        capacidad = self.capacidad_bateria
        # reserva de batería para los pasos de más que da la exploración
        margen = capacidad // 8
        regreso = self._bfs(list(self.recargas))
        objetivos, actual, carga = [self.inicio], self.inicio, capacidad
        pendientes = set(self.casillas) - {self.inicio}
        while pendientes:
            ida = self.distancias(actual)
            posibles = [c for c in pendientes if carga - ida[c] - regreso[c] >= margen]
            if not posibles and carga < capacidad:
                # recarga alcanzable que deja más cerca de lo que falta por limpiar
                actual = min((r for r in self.recargas if ida[r] <= carga),
                             key=lambda r: ida[r] + min(self.distancias(r)[c]
                                                        for c in pendientes))
                objetivos.append(actual)
                pendientes.discard(actual)
                carga = capacidad
                continue
            # la más cercana; en empate, la más alejada de las recargas
            casilla = min(posibles or pendientes, key=lambda c: (ida[c], -regreso[c], c))
            carga = capacidad if casilla in self.recargas else carga - ida[casilla]
            actual = casilla
            pendientes.discard(casilla)
            objetivos.append(casilla)
        return objetivos

    # ---------- estado y dinámica ----------

    def reiniciar(self):
        # el inicio es el primer objetivo y ya está cumplido
        self.avance = 1
        self.bateria = self.capacidad_bateria
        return super().reiniciar()

    @property
    def completo(self):
        return self.avance >= len(self.objetivos)

    @property
    def casilla_objetivo(self):
        # siguiente casilla de la lista (la salida cuando ya no quedan)
        return self.salida if self.completo else self.objetivos[self.avance]

    @property
    def dimensiones(self):
        # (objetivos cumplidos, posición, batería); el avance va primero porque solo crece
        return (len(self.objetivos) + 1, self.filas * self.columnas,
                self.capacidad_bateria + 1)

    @property
    def estado(self):
        return self.avance, self.celda(self.posicion), max(0, self.bateria)

    def _recompensa_movimiento(self, anterior, casilla):
        # costo del paso más el premio del objetivo o la guía de distancia hacia él
        recompensa = self.recompensas["paso"]
        objetivo = self.casilla_objetivo
        if casilla == objetivo and not self.completo:
            self.avance += 1
            return recompensa + self.recompensas["objetivo"]
        # +1 si se acerca al objetivo y −1 si se aleja
        distancias = self.distancias(objetivo)
        return recompensa + distancias[anterior] - distancias[casilla]

    def _despues_de_mover(self, anterior):
        # cada acción gasta una unidad; pisar inicio o fin recarga la batería
        self.bateria = (self.capacidad_bateria if self.posicion in self.recargas
                        else self.bateria - 1)
        if self.posicion == self.salida and self.completo:
            return self._terminar("salida")
        if self.bateria <= 0:
            return self._terminar("bateria")
        return 0
