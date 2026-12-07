# robot limpiador: sala abierta (sin paredes, obstáculos ni lodo) con batería;
# el inicio y el fin son estaciones de recarga
import random

from laberinto import Tablero

TAMANOS = (5, 7, 9)
# la siguiente casilla se sortea entre las que están a lo sumo a tantos pasos más
# que la pendiente más cercana (0: solo se sortean los empates)
HOLGURA = 2


class Limpiador(Tablero):
    RECOMPENSAS = {"paso": -1, "obstaculo": -10, "bateria": -200, "salida": 100,
                   # premio por alcanzar la casilla objetivo actual
                   "objetivo": 10}

    def __init__(self, tamano=TAMANOS[0], recompensas=None, holgura=HOLGURA,
                 objetivos=None):
        if tamano not in TAMANOS:
            raise ValueError(f"El robot limpiador usa tableros de {TAMANOS} casillas por lado.")
        super().__init__(tamano, tamano, (0, 0), (tamano - 1, tamano - 1), recompensas)
        self.tamano = tamano
        self.recargas = {self.inicio, self.salida}
        # con filas + columnas se va y vuelve de cualquier casilla a la recarga más cercana
        self.capacidad_bateria = self.filas + self.columnas
        self.holgura = max(0, int(holgura))
        # el orden se sortea al crear el tablero y queda fijo para entrenar y ejecutar
        self.objetivos = list(objetivos or self._ordenar_objetivos())
        self.reiniciar()

    @property
    def reglas(self):
        return {"recompensas": self.recompensas, "holgura": self.holgura}

    def rehacer(self, **cambios):
        # misma sala con otras reglas; el orden se conserva si no cambia el azar
        reglas = {**self.reglas, **cambios}
        misma = reglas["holgura"] == self.holgura
        return Limpiador(self.tamano, objetivos=self.objetivos if misma else None, **reglas)

    def clonar(self):
        # copia con el mismo orden para entrenar sin mover el tablero visible
        return self.rehacer()

    def _ordenar_objetivos(self):
        # orden de limpieza sorteado, con paradas de recarga intercaladas para que
        # nunca falte batería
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
            # al azar entre las cercanas: hasta «holgura» pasos más que la más cercana
            candidatas = posibles or pendientes
            cercania = min(ida[c] for c in candidatas)
            casilla = random.choice([c for c in candidatas
                                     if ida[c] <= cercania + self.holgura])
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
        # (objetivos cumplidos, posición, batería): la batería debe estar en el estado
        # para que agotarla se atribuya a la situación que lo causó
        return (len(self.objetivos) + 1, self.filas * self.columnas,
                self.capacidad_bateria + 1)

    @property
    def estado(self):
        return self.estado_en(self.posicion)

    def estado_en(self, casilla):
        # estado que tendría el robot en esa casilla con el mismo avance y batería
        # (sirve para dibujar la tabla q sobre el tablero)
        return self.avance, self.celda(casilla), max(0, self.bateria)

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
