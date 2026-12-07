# pantalla única para generar, entrenar y ejecutar los agentes
import textwrap
import threading
import time

import pygame

from agente import entrenar_bellman, entrenar_tabla_q, limite_pasos
from cargador import seleccionar_y_configurar
from laberinto import (Laberinto, MINIMO_ATAJOS_ENEMIGO, RECOMPENSAS_LABERINTO,
                       TAMANO)

# paleta monocromática: el contraste comunica los estados, no el color
FONDO, LIBRE, PANEL = (9, 9, 9), (17, 17, 17), (13, 13, 13)
TEXTO, SECUNDARIO, DESACTIVADO = (238, 238, 238), (145, 145, 145), (65, 65, 65)
TRAZO, RASTRO, LODO = (218, 218, 218), (245, 111, 66), (29, 29, 29)
OBSTACULO = (78, 78, 78)
RECARGA, ENEMIGO = (80, 155, 210), (220, 76, 76)

# valores que se cargan al elegir cada modo (tablero e hiperparámetros de la tabla q)
LIMPIEZA = {"atajos": 80, "lodo": 0, "tesoros": 0, "alfa": 50,
            "epsilon_min": 0, "episodios": 2500}
VALORES_MODO = {
    "ruta": LIMPIEZA,
    # con batería los episodios son cortos al principio y con enemigo hay que aprender a esperar
    "bateria": {**LIMPIEZA, "episodios": 10000},
    "enemigo": {**LIMPIEZA, "episodios": 20000},
    "laberinto": {"atajos": 10, "lodo": 20, "tesoros": 2, "alfa": 50,
                  "epsilon_min": 0, "episodios": 2500},
}
NOMBRES_MODO = {"ruta": "Limpieza", "bateria": "Batería", "enemigo": "Enemigo",
                "laberinto": "Laberinto"}
ETIQUETAS = {
    "filas": "Filas", "columnas": "Columnas", "atajos": "Atajos %",
    "lodo": "Lodo", "tesoros": "Tesoros",
    "inicio_fila": "Inicio fila", "inicio_columna": "Inicio col.",
    "fin_fila": "Fin fila", "fin_columna": "Fin col.",
    "pen_paso": "Pen. paso", "pen_obstaculo": "Pen. choque",
    "pen_lodo": "Pen. lodo", "pen_bateria": "Pen. batería",
    "pen_enemigo": "Pen. enemigo", "mov_enemigo": "Patrulla azar",
    "alfa": "α (%)", "gamma": "γ (%)", "epsilon": "ε inicial (%)",
    "epsilon_min": "ε mínimo (%)", "episodios": "Episodios",
}
RESULTADOS = {"salida": "Salida alcanzada", "bateria": "Batería agotada",
              "enemigo": "El enemigo atrapó al agente",
              None: "Límite de movimientos alcanzado"}


def escribir(superficie, fuentes, tipo, mensaje, color, centro=None, posicion=None):
    imagen = fuentes[tipo].render(mensaje, True, color)
    superficie.blit(imagen, imagen.get_rect(center=centro) if centro else posicion)


class PantallaJuego:
    INICIAL, ENTRENANDO, LISTO, EJECUTANDO, FINALIZADO = range(5)
    VELOCIDADES = (0.5, 1, 2, 5, 10)
    FILAS_CONTROLES = 11
    METODOS = {"bellman": "Bellman", "tabla_q": "Tabla Q"}
    PASOS_PARAMETRO = {"episodios": 500}
    # segundos por movimiento a velocidad ×1
    INTERVALO_BASE = .35

    def __init__(self, ventana, fuentes):
        self.ventana, self.fuentes = ventana, fuentes
        self.modo, self.metodo = "ruta", "bellman"
        self.tesoro_obligatorio = True
        # mapa cargado (nombre, cuadrícula, mapeo, paredes) para rehacerlo al cambiar de modo
        self.cargado, self.recompensas_mapa = None, {}
        # circuito elegido a mano para el enemigo y casillas mientras se traza
        self.circuito, self.trazando = None, None
        self.agente, self.fase, self.progreso = None, self.INICIAL, 0
        self.version_entrenamiento = 0
        self.velocidad = 1
        self.parametros = {
            "filas": TAMANO, "columnas": TAMANO, "atajos": 80, "lodo": 0,
            "tesoros": 0, "inicio_fila": 1, "inicio_columna": 1,
            "fin_fila": TAMANO, "fin_columna": TAMANO,
            "pen_paso": 1, "pen_obstaculo": 10, "pen_lodo": 2,
            "pen_bateria": 200, "pen_enemigo": 200, "mov_enemigo": 6,
            # α, γ y ε van en % porque los campos son enteros
            "alfa": 50, "gamma": 99, "epsilon": 100, "epsilon_min": 0,
            "episodios": 2500,
        }
        self.parametros.update(VALORES_MODO[self.modo])
        self.entradas = {n: str(v) for n, v in self.parametros.items()}
        self.campo_activo, self.reemplazar_entrada = None, False
        self._crear_controles()
        self.laberinto = Laberinto(**self._configuracion_generada())
        self._aceptar_nuevo_laberinto("Configura los valores y genera un laberinto.")

    def _crear_controles(self):
        self.botones = {
            "generar": (pygame.Rect(770, 500, 140, 36), "Generar"),
            "cargar": (pygame.Rect(920, 500, 140, 36), "Cargar archivo"),
            "entrenar": (pygame.Rect(1070, 500, 140, 36), "Entrenar"),
            "ejecutar": (pygame.Rect(770, 546, 140, 36), "Ejecutar"),
            "reiniciar": (pygame.Rect(920, 546, 140, 36), "Reiniciar"),
            "metodo": (pygame.Rect(1070, 546, 140, 36), "Método"),
            # botón que cambia según el modo (circuito o tesoro obligatorio)
            "contexto": (pygame.Rect(1070, 592, 140, 24), ""),
        }
        self.botones_modo = {
            modo: pygame.Rect(770 + i * 110, 72, 104, 34)
            for i, modo in enumerate(NOMBRES_MODO)}
        self.botones_velocidad = {
            factor: pygame.Rect(850 + i * 42, 592, 38, 24)
            for i, factor in enumerate(self.VELOCIDADES)}
        # cada parámetro tiene botón −, campo editable y botón +
        self.controles = {}
        for indice, nombre in enumerate(self.parametros):
            columna, fila = divmod(indice, self.FILAS_CONTROLES)
            x, y = 877 + columna * 220, 120 + fila * 34
            self.controles[nombre] = (pygame.Rect(x, y, 25, 28),
                                      pygame.Rect(x + 28, y, 35, 28),
                                      pygame.Rect(x + 66, y, 25, 28))

    # ---------- eventos ----------

    def _habilitado(self, nombre):
        detenido = (self.INICIAL, self.LISTO, self.FINALIZADO)
        fases = {
            "generar": range(5), "cargar": range(5),
            "entrenar": (self.INICIAL, self.FINALIZADO),
            "ejecutar": (self.LISTO,), "reiniciar": (self.FINALIZADO,),
            "metodo": detenido, "contexto": detenido,
        }
        if nombre == "contexto" and self.modo not in ("enemigo", "laberinto"):
            return False
        return self.fase in fases[nombre]

    def procesar_evento(self, evento):
        if evento.type == pygame.KEYDOWN and self.campo_activo:
            self._procesar_tecla(evento)
            return
        if evento.type != pygame.MOUSEBUTTONDOWN or evento.button != 1:
            return
        acciones = {
            "generar": self._generar, "cargar": self._cargar,
            "entrenar": self._iniciar_entrenamiento, "ejecutar": self._ejecutar,
            "reiniciar": self._reiniciar, "metodo": self._cambiar_metodo,
            "contexto": self._accion_contexto,
        }
        self._confirmar_campo()
        for nombre, (rectangulo, _) in self.botones.items():
            if rectangulo.collidepoint(evento.pos) and self._habilitado(nombre):
                acciones[nombre]()
                return
        for factor, rectangulo in self.botones_velocidad.items():
            if rectangulo.collidepoint(evento.pos):
                self.velocidad = factor
                return
        for modo, rectangulo in self.botones_modo.items():
            if rectangulo.collidepoint(evento.pos):
                self._cambiar_modo(modo)
                return
        for nombre, (menos, campo, mas) in self.controles.items():
            if campo.collidepoint(evento.pos):
                self.campo_activo, self.reemplazar_entrada = nombre, True
                return
            for rectangulo, cambio in ((menos, -1), (mas, 1)):
                if rectangulo.collidepoint(evento.pos):
                    self._ajustar_parametro(nombre, cambio)
                    return
        if self.trazando is not None:
            self._clic_en_tablero(evento.pos)

    def _procesar_tecla(self, evento):
        nombre = self.campo_activo
        if evento.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._confirmar_campo()
        elif evento.key == pygame.K_ESCAPE:
            self.entradas[nombre] = str(self.parametros[nombre])
            self.campo_activo = None
        elif evento.key == pygame.K_BACKSPACE:
            # la primera tecla borra todo el campo; las siguientes, un dígito
            self.entradas[nombre] = ("" if self.reemplazar_entrada
                                     else self.entradas[nombre][:-1])
            self.reemplazar_entrada = False
        elif evento.unicode.isdigit():
            if self.reemplazar_entrada:
                self.entradas[nombre], self.reemplazar_entrada = evento.unicode, False
            elif len(self.entradas[nombre]) < 5:
                self.entradas[nombre] += evento.unicode

    def _confirmar_campo(self):
        if self.campo_activo is None:
            return
        nombre, self.campo_activo = self.campo_activo, None
        try:
            valor = int(self.entradas[nombre])
        except ValueError:
            valor = self.parametros[nombre]
        self._fijar_parametro(nombre, valor)

    def _ajustar_parametro(self, nombre, cambio):
        paso = self.PASOS_PARAMETRO.get(nombre, 1)
        self._fijar_parametro(nombre, self.parametros[nombre] + cambio * paso)

    def _fijar_parametro(self, nombre, valor):
        minimo, maximo = self._limites_parametro(nombre)
        self.parametros[nombre] = max(minimo, min(maximo, valor))
        if nombre in ("filas", "columnas") or nombre.startswith(("inicio_", "fin_")):
            self._normalizar_parametros()
        self.entradas = {n: str(v) for n, v in self.parametros.items()}
        if nombre in ("alfa", "gamma", "epsilon", "epsilon_min", "episodios"):
            self.mensaje = "Hiperparámetros actualizados; pulsa Entrenar."
        elif nombre == "mov_enemigo":
            self._nueva_patrulla()
        elif self.cargado and nombre.startswith("pen_"):
            # las recompensas se aplican al mapa cargado sin perderlo
            self._reconstruir_cargado()
        else:
            self.mensaje = "Parámetros modificados; pulsa Generar."

    def _limites_parametro(self, nombre):
        filas, columnas = self.parametros["filas"], self.parametros["columnas"]
        # todas las casillas menos inicio y fin
        disponibles = filas * columnas - 2
        limites = {
            "filas": (2, 20), "columnas": (2, 20),
            "atajos": (MINIMO_ATAJOS_ENEMIGO if self.modo == "enemigo" else 0, 100),
            "lodo": (0, disponibles - self.parametros["tesoros"]),
            "tesoros": (0, min(8, disponibles - self.parametros["lodo"])),
            "inicio_fila": (1, filas), "inicio_columna": (1, columnas),
            "fin_fila": (1, filas), "fin_columna": (1, columnas),
            "pen_paso": (1, 99), "pen_obstaculo": (1, 999), "pen_lodo": (1, 99),
            "pen_bateria": (1, 999), "pen_enemigo": (1, 999),
            "mov_enemigo": (1, 40), "alfa": (1, 100), "gamma": (0, 100),
            "epsilon": (0, 100), "epsilon_min": (0, 100),
            "episodios": (100, 50000),
        }
        minimo, maximo = limites[nombre]
        return minimo, max(minimo, maximo)

    def _normalizar_parametros(self):
        # mantiene inicio, fin, lodo y tesoros válidos tras cambiar el tamaño
        p = self.parametros
        p["inicio_fila"] = min(p["inicio_fila"], p["filas"])
        p["fin_fila"] = min(p["fin_fila"], p["filas"])
        p["inicio_columna"] = min(p["inicio_columna"], p["columnas"])
        p["fin_columna"] = min(p["fin_columna"], p["columnas"])
        if (p["inicio_fila"], p["inicio_columna"]) == (p["fin_fila"], p["fin_columna"]):
            esquina = (p["filas"], p["columnas"])
            p["fin_fila"], p["fin_columna"] = (
                esquina if (p["inicio_fila"], p["inicio_columna"]) != esquina else (1, 1))
        for nombre in ("tesoros", "lodo", "atajos"):
            minimo, maximo = self._limites_parametro(nombre)
            p[nombre] = max(minimo, min(maximo, p[nombre]))

    # ---------- construcción del laberinto ----------

    def _recompensas(self):
        recompensas = {
            "paso": -self.parametros["pen_paso"],
            "obstaculo": -self.parametros["pen_obstaculo"],
            "lodo": -self.parametros["pen_lodo"],
            "bateria": -self.parametros["pen_bateria"],
            "enemigo": -self.parametros["pen_enemigo"],
        }
        # un mapa cargado trae sus premios; el modo laberinto usa los suyos
        if self.recompensas_mapa:
            recompensas.update(tesoro=self.recompensas_mapa["tesoro"],
                               salida=self.recompensas_mapa["salida"])
        elif self.modo == "laberinto":
            recompensas.update(RECOMPENSAS_LABERINTO)
        return recompensas

    def _configuracion(self):
        # reglas comunes a un laberinto generado o cargado
        return {"modo": self.modo, "recompensas": self._recompensas(),
                "tesoro_obligatorio": self.tesoro_obligatorio,
                "pasos_enemigo": self.parametros["mov_enemigo"]}

    def _configuracion_generada(self):
        p = self.parametros
        return {**self._configuracion(), "filas": p["filas"],
                "columnas": p["columnas"],
                "inicio": (p["inicio_fila"] - 1, p["inicio_columna"] - 1),
                "salida": (p["fin_fila"] - 1, p["fin_columna"] - 1),
                "aperturas": p["atajos"], "cantidad_lodo": p["lodo"],
                "cantidad_tesoros": p["tesoros"]}

    def _generar(self):
        # un tablero nuevo descarta el circuito trazado (ya no encaja)
        self.cargado, self.recompensas_mapa = None, {}
        self.circuito = self.trazando = None
        try:
            self.laberinto = Laberinto(**self._configuracion_generada())
        except ValueError as error:
            self.mensaje = str(error)
            return
        self._aceptar_nuevo_laberinto("Laberinto generado.")

    def _cargar(self):
        try:
            resultado = seleccionar_y_configurar()
        except (OSError, UnicodeError, ValueError, RuntimeError) as error:
            self.mensaje = f"No se pudo cargar: {error}"
            return
        if resultado is None:
            return
        ruta, cuadricula, mapeo, paredes, recompensas = resultado
        anterior = (self.modo, self.cargado, self.recompensas_mapa,
                    self.circuito, dict(self.parametros))
        self.recompensas_mapa, self.circuito = recompensas or {}, None
        if recompensas:
            # el mapa trae sus reglas: se abre en modo laberinto con sus recompensas
            self.modo = "laberinto"
            for nombre, valor in VALORES_MODO["laberinto"].items():
                self._fijar_sin_efectos(nombre, valor)
            for clave, nombre in (("paso", "pen_paso"), ("lodo", "pen_lodo"),
                                  ("obstaculo", "pen_obstaculo")):
                self._fijar_sin_efectos(nombre, -recompensas[clave])
        self.cargado = (ruta.rsplit("/", 1)[-1], cuadricula, mapeo, paredes)
        if not self._reconstruir_cargado():
            (self.modo, self.cargado, self.recompensas_mapa, self.circuito,
             self.parametros) = anterior
            self.entradas = {n: str(v) for n, v in self.parametros.items()}

    def _fijar_sin_efectos(self, nombre, valor):
        minimo, maximo = self._limites_parametro(nombre)
        self.parametros[nombre] = max(minimo, min(maximo, valor))

    def _reconstruir_cargado(self):
        # vuelve a crear el mapa cargado con el modo y los parámetros actuales
        nombre, cuadricula, mapeo, paredes = self.cargado
        configuracion = self._configuracion()
        if self.circuito and self.modo == "enemigo":
            configuracion["ruta_enemigo"] = self.circuito
        try:
            self.laberinto = Laberinto.desde_cuadricula(
                cuadricula, mapeo, paredes, **configuracion)
        except ValueError as error:
            self.mensaje = f"No se pudo usar {nombre} en este modo: {error}"
            return False
        self._sincronizar_parametros()
        self._aceptar_nuevo_laberinto(f"{nombre} · modo {NOMBRES_MODO[self.modo]}")
        return True

    def _sincronizar_parametros(self):
        # los campos reflejan el mapa cargado
        lab = self.laberinto
        self.parametros.update(
            filas=lab.filas, columnas=lab.columnas, lodo=len(lab.lodo),
            tesoros=len(lab.tesoros), inicio_fila=lab.inicio[0] + 1,
            inicio_columna=lab.inicio[1] + 1, fin_fila=lab.salida[0] + 1,
            fin_columna=lab.salida[1] + 1)
        self.entradas = {n: str(v) for n, v in self.parametros.items()}

    def _aceptar_nuevo_laberinto(self, mensaje):
        # cualquier cambio del entorno invalida el entrenamiento anterior
        self.version_entrenamiento += 1
        self.agente, self.fase, self.progreso = None, self.INICIAL, 0
        self.mensaje = mensaje
        self._actualizar_geometria()
        self._colocar_en_inicio()

    def _cambiar_modo(self, modo):
        anterior, self.modo = self.modo, modo
        self.trazando = None
        # cada modo trae sus valores iniciales de tablero e hiperparámetros
        for nombre, valor in VALORES_MODO[modo].items():
            self._fijar_sin_efectos(nombre, valor)
        self._normalizar_parametros()
        self.entradas = {n: str(v) for n, v in self.parametros.items()}
        if self.cargado:
            if not self._reconstruir_cargado():
                self.modo = anterior
        else:
            self._generar()

    def _cambiar_metodo(self):
        self.metodo = "tabla_q" if self.metodo == "bellman" else "bellman"
        self._aceptar_nuevo_laberinto(
            f"Método de entrenamiento: {self.METODOS[self.metodo]}.")

    # ---------- enemigo y tesoro ----------

    def _accion_contexto(self):
        if self.modo == "laberinto":
            self.tesoro_obligatorio = not self.tesoro_obligatorio
            self.laberinto.tesoro_obligatorio = self.tesoro_obligatorio
            estado = "obligatorio" if self.tesoro_obligatorio else "opcional"
            self._aceptar_nuevo_laberinto(f"Tesoro {estado}; pulsa Entrenar.")
        elif self.trazando is None:
            self.trazando = []
            self._aceptar_nuevo_laberinto(
                "Haz clic en casillas contiguas para trazar el circuito; "
                "clic en la primera lo cierra y en la última la quita.")
        else:
            self._terminar_circuito()

    def _clic_en_tablero(self, punto):
        columna = (punto[0] - self.origen_x) // self.lado
        fila = (punto[1] - self.origen_y) // self.lado
        casilla = fila, columna
        if not self.laberinto._dentro(casilla):
            return
        trazo = self.trazando
        if trazo and casilla == trazo[-1]:
            trazo.pop()
        elif trazo and casilla == trazo[0] and len(trazo) > 2:
            if casilla in self.laberinto.vecinos(trazo[-1]):
                self._terminar_circuito()
            else:
                self.mensaje = "Para cerrar, la primera casilla debe ser vecina de la última."
        elif casilla in self.laberinto.recargas or casilla in self.laberinto.obstaculos:
            self.mensaje = "El enemigo no puede pisar recargas ni obstáculos."
        elif casilla in trazo:
            self.mensaje = "Esa casilla ya está en el circuito."
        elif trazo and casilla not in self.laberinto.vecinos(trazo[-1]):
            self.mensaje = "Elige una casilla contigua a la última (sin pared en medio)."
        else:
            trazo.append(casilla)
            self.mensaje = f"Circuito: {len(trazo)} casillas."

    def _terminar_circuito(self):
        celdas, self.trazando = self.trazando, None
        if not celdas:
            self.mensaje = "Circuito vacío: se mantiene la patrulla anterior."
            return
        try:
            ruta = self.laberinto.circuito_enemigo(celdas)
        except ValueError as error:
            self.mensaje = str(error)
            return
        self.circuito = ruta
        if self.cargado:
            self._reconstruir_cargado()
        else:
            # mismo tablero con la patrulla nueva (el orden de objetivos depende de ella)
            lab = self.laberinto
            self.laberinto = Laberinto(
                lab.distribucion, filas=lab.filas, columnas=lab.columnas,
                inicio=lab.inicio, salida=lab.salida, ruta_enemigo=ruta,
                **self._configuracion())
            self._aceptar_nuevo_laberinto("")
        forma = "circuito cerrado" if len(ruta) == len(celdas) else "ida y vuelta"
        aviso = ("" if self.laberinto.patrulla_segura(ruta) else
                 " Ojo: deja casillas imposibles de limpiar sin chocar.")
        self.mensaje = f"Patrulla de {len(celdas)} casillas ({forma}).{aviso}"

    def _nueva_patrulla(self):
        # patrulla al azar de la longitud pedida (descarta el circuito trazado)
        self.circuito = self.trazando = None
        if self.cargado:
            self._reconstruir_cargado()
        elif self.laberinto.usa_enemigo:
            lab = self.laberinto
            self.laberinto = Laberinto(
                lab.distribucion, filas=lab.filas, columnas=lab.columnas,
                inicio=lab.inicio, salida=lab.salida, **self._configuracion())
            self._aceptar_nuevo_laberinto("Patrulla del enemigo actualizada.")
        else:
            self.mensaje = "Longitud guardada para el modo Enemigo."

    # ---------- entrenamiento y ejecución ----------

    def _hiperparametros(self):
        p = self.parametros
        return {"episodios": p["episodios"], "alfa": p["alfa"] / 100,
                "gamma": p["gamma"] / 100, "epsilon": p["epsilon"] / 100,
                "epsilon_minimo": min(p["epsilon_min"], p["epsilon"]) / 100}

    def _iniciar_entrenamiento(self):
        if self.trazando is not None:
            self._terminar_circuito()
        self._aceptar_nuevo_laberinto("Entrenando…")
        self.fase = self.ENTRENANDO
        # se entrena sobre una copia para no mover el agente visible
        threading.Thread(target=self._trabajo_entrenamiento,
                         args=(self.laberinto.clonar(), self.version_entrenamiento),
                         daemon=True).start()

    def _trabajo_entrenamiento(self, copia, version):
        # hilo de fondo; si el entorno cambió mientras tanto, el resultado se descarta
        def informar_progreso(valor):
            if version == self.version_entrenamiento:
                self.progreso = valor

        entrenar = entrenar_tabla_q if self.metodo == "tabla_q" else entrenar_bellman
        try:
            agente = entrenar(copia, informar_progreso=informar_progreso,
                              **self._hiperparametros())
        except (ValueError, MemoryError) as error:
            if version == self.version_entrenamiento:
                self.fase, self.mensaje = self.INICIAL, f"No se pudo entrenar: {error}"
            return
        if version != self.version_entrenamiento:
            return
        resultado, pasos, puntos = agente.evaluacion
        textos = {"salida": f"llega a la meta en {pasos} pasos ({puntos} pts)",
                  "bateria": f"se queda sin batería tras {pasos} pasos",
                  "enemigo": f"el enemigo lo atrapa tras {pasos} pasos",
                  None: f"no termina en {pasos} pasos"}
        if agente.metodo == "tabla_q":
            resumen = (f"Tabla Q: {len(agente.tabla_q.visitados):,} estados "
                       f"visitados, {agente.episodios_exitosos}/"
                       f"{self.parametros['episodios']} episodios exitosos.")
        else:
            resumen = (f"Bellman: {agente.total_estados:,} estados, "
                       f"{agente.iteraciones:,} barridos.")
        self.agente, self.fase, self.progreso = agente, self.LISTO, 100
        self.mensaje = f"{resumen} Política (ε = 0): {textos[resultado]}."

    def _ejecutar(self):
        self._colocar_en_inicio()
        self.fase = self.EJECUTANDO

    def _reiniciar(self):
        self._colocar_en_inicio()
        self.fase = self.LISTO

    def _colocar_en_inicio(self):
        self.estado = self.laberinto.reiniciar()
        self.rastro, self.avisos = [self.laberinto.posicion], []
        self.ultimo_movimiento = time.monotonic()

    def actualizar(self):
        # avanza un paso de la ejecución visual cuando toca según la velocidad
        if (self.fase != self.EJECUTANDO or time.monotonic() - self.ultimo_movimiento
                < self.INTERVALO_BASE / self.velocidad):
            return
        self.ultimo_movimiento = time.monotonic()
        # visualización: ε = 0 y sin actualizar la tabla
        accion = self.agente.elegir_accion(self.estado, explorar=False)
        self.estado, recompensa, terminado = self.laberinto.mover(accion)
        self.rastro.append(self.laberinto.posicion)
        fila, columna = self.laberinto.posicion
        # número flotante con la recompensa del paso
        self.avisos.append([f"{recompensa:+d}",
                            self.origen_x + columna * self.lado + self.lado // 2,
                            self.origen_y + fila * self.lado, 255,
                            SECUNDARIO if recompensa < 0 else TEXTO])
        if terminado or self.laberinto.pasos >= limite_pasos(self.laberinto):
            self.fase = self.FINALIZADO
            self.mensaje = (f"{RESULTADOS[self.laberinto.resultado]} · "
                            f"{self.laberinto.pasos} pasos · "
                            f"{self.laberinto.puntuacion} puntos")

    # ---------- dibujo ----------

    def _actualizar_geometria(self):
        # tamaño de casilla para que el tablero quepa en 700 px, centrado
        disponible = 700
        lab = self.laberinto
        self.lado = max(20, min(54, disponible // max(lab.filas, lab.columnas)))
        self.origen_x = 30 + (disponible - lab.columnas * self.lado) // 2
        self.origen_y = 60 + (disponible - lab.filas * self.lado) // 2

    def _centro(self, casilla):
        return (self.origen_x + casilla[1] * self.lado + self.lado // 2,
                self.origen_y + casilla[0] * self.lado + self.lado // 2)

    def dibujar(self):
        self.ventana.fill(FONDO)
        self._dibujar_laberinto()
        self._dibujar_patrulla()
        self._dibujar_agentes()
        self._dibujar_panel()
        self._dibujar_avisos()

    def _dibujar_laberinto(self):
        lab, lado, ventana = self.laberinto, self.lado, self.ventana
        recorridas = set(self.rastro[:-1])
        for fila in range(lab.filas):
            for columna in range(lab.columnas):
                casilla = fila, columna
                x, y = self.origen_x + columna * lado, self.origen_y + fila * lado
                cx, cy = self._centro(casilla)
                color = (OBSTACULO if casilla in lab.obstaculos
                         else LODO if casilla in lab.lodo else LIBRE)
                pygame.draw.rect(ventana, color, (x + 1, y + 1, lado - 2, lado - 2))
                pygame.draw.rect(ventana, (35, 35, 35), (x, y, lado, lado), 1)
                if lab.usa_bateria and casilla in lab.recargas:
                    # recarga: cuadro azul con una cruz
                    m = max(3, lado // 8)
                    pygame.draw.rect(ventana, RECARGA, (x + m, y + m, lado - 2 * m, lado - 2 * m), 2)
                    pygame.draw.line(ventana, RECARGA, (cx, y + m + 3), (cx, y + lado - m - 3), 2)
                    pygame.draw.line(ventana, RECARGA, (x + m + 3, cy), (x + lado - m - 3, cy), 2)
                if casilla in recorridas:
                    marca = max(3, lado // 9)
                    pygame.draw.rect(ventana, RASTRO, (cx - marca // 2, cy - marca // 2, marca, marca))
                if casilla == lab.salida:
                    m = max(4, lado // 5)
                    pygame.draw.rect(ventana, TRAZO, (x + m, y + m, lado - 2 * m, lado - 2 * m), 2)
                elif casilla in lab.tesoros and casilla not in lab.tesoros_recogidos:
                    # tesoro: rombo con un punto
                    r = max(5, lado // 3)
                    pygame.draw.polygon(ventana, TRAZO, ((cx, cy - r), (cx + r, cy),
                                                         (cx, cy + r), (cx - r, cy)), 2)
                    pygame.draw.circle(ventana, TRAZO, (cx, cy), max(2, lado // 18))
                elif casilla in lab.lodo:
                    # lodo: rayas diagonales
                    for d in range(max(5, lado // 5), lado - 4, max(6, lado // 4)):
                        pygame.draw.line(ventana, SECUNDARIO, (x + d, y + lado - 5),
                                         (x + min(lado - 4, d + lado // 5), y + 5), 1)
                elif casilla in lab.obstaculos:
                    m = max(4, lado // 5)
                    pygame.draw.line(ventana, TRAZO, (x + m, y + m), (x + lado - m, y + lado - m), 2)
                    pygame.draw.line(ventana, TRAZO, (x + lado - m, y + m), (x + m, y + lado - m), 2)
        for (f1, c1), (f2, c2) in lab.paredes:
            # pared vertical entre columnas u horizontal entre filas
            if f1 == f2:
                x, y = self.origen_x + max(c1, c2) * lado, self.origen_y + f1 * lado
                pygame.draw.line(ventana, TRAZO, (x, y), (x, y + lado), 3)
            else:
                x, y = self.origen_x + c1 * lado, self.origen_y + max(f1, f2) * lado
                pygame.draw.line(ventana, TRAZO, (x, y), (x + lado, y), 3)
        pygame.draw.rect(ventana, TRAZO, (self.origen_x, self.origen_y,
                                          lab.columnas * lado, lab.filas * lado), 3)
        objetivo = lab.casilla_objetivo
        if objetivo is not None and not lab.terminado:
            # marco naranja en el siguiente objetivo del orden de limpieza
            m = max(2, lado // 10)
            pygame.draw.rect(ventana, RASTRO, (self.origen_x + objetivo[1] * lado + m,
                                               self.origen_y + objetivo[0] * lado + m,
                                               lado - 2 * m, lado - 2 * m), 2)

    def _dibujar_patrulla(self):
        # línea roja con el recorrido del enemigo (o el circuito que se está trazando)
        celdas = self.trazando if self.trazando is not None else self.laberinto.ruta_enemigo
        if not celdas:
            return
        puntos = [self._centro(c) for c in celdas]
        cerrado = self.trazando is None and len(celdas) > 2
        if len(puntos) > 1:
            pygame.draw.lines(self.ventana, ENEMIGO, cerrado, puntos, 1)
        for punto in puntos:
            pygame.draw.circle(self.ventana, ENEMIGO, punto, max(2, self.lado // 14))

    def _dibujar_agentes(self):
        cx, cy = self._centro(self.laberinto.posicion)
        radio = max(6, min(18, self.lado // 3))
        pygame.draw.circle(self.ventana, FONDO, (cx, cy), radio)
        pygame.draw.circle(self.ventana, TEXTO, (cx, cy), radio, 2)
        punta = max(4, radio // 2)
        pygame.draw.polygon(self.ventana, TEXTO, ((cx - punta // 2, cy - punta),
                                                  (cx + punta, cy),
                                                  (cx - punta // 2, cy + punta)))
        if self.laberinto.posicion_enemigo is not None and self.trazando is None:
            ex, ey = self._centro(self.laberinto.posicion_enemigo)
            r = max(6, min(17, self.lado // 3))
            pygame.draw.circle(self.ventana, ENEMIGO, (ex, ey), r, 2)
            pygame.draw.line(self.ventana, ENEMIGO, (ex - r // 2, ey - r // 2), (ex + r // 2, ey + r // 2), 2)
            pygame.draw.line(self.ventana, ENEMIGO, (ex + r // 2, ey - r // 2), (ex - r // 2, ey + r // 2), 2)

    def _boton(self, rectangulo, etiqueta, habilitado=True, seleccionado=False,
               fuente="pequena"):
        # botón con borde; se invierte al pasar el ratón y se oscurece si está elegido
        sobre = habilitado and rectangulo.collidepoint(pygame.mouse.get_pos())
        fondo = TEXTO if sobre else (DESACTIVADO if seleccionado else PANEL)
        pygame.draw.rect(self.ventana, fondo, rectangulo)
        pygame.draw.rect(self.ventana, TEXTO if habilitado else DESACTIVADO, rectangulo, 1)
        color = FONDO if sobre else (TEXTO if habilitado else DESACTIVADO)
        escribir(self.ventana, self.fuentes, fuente, etiqueta, color,
                 centro=rectangulo.center)

    def _etiqueta_contexto(self):
        if self.modo == "laberinto":
            return f"Tesoro: {'obligatorio' if self.tesoro_obligatorio else 'opcional'}"
        if self.modo == "enemigo":
            return "Terminar circuito" if self.trazando is not None else "Trazar circuito"
        return ""

    def _descripcion_enemigo(self):
        ruta = self.laberinto.ruta_enemigo
        if not ruta:
            return "sin patrulla"
        if self.circuito:
            return f"circuito trazado de {len(ruta)} pasos por vuelta"
        return f"al azar, {len(ruta) // 2} pasos de ida y vuelta"

    def _detalles(self):
        # líneas de texto con las reglas y el estado actual
        lab, p, r = self.laberinto, self.parametros, self.laberinto.recompensas
        entrenamiento = f"Entrenamiento: {self.METODOS[self.metodo]} · γ {p['gamma'] / 100:.2f}"
        if self.metodo == "tabla_q":
            entrenamiento += (f" · {p['episodios']} ep. · α {p['alfa'] / 100:.2f}"
                              f" · ε {p['epsilon'] / 100:.2f}→{p['epsilon_min'] / 100:.2f}")
        detalles = [f"Modo activo: {NOMBRES_MODO[lab.modo]}", entrenamiento]
        if lab.objetivo == "tesoro":
            regla = "obligatorio" if lab.tesoro_obligatorio else "opcional"
            detalles.append(f"Tesoros {len(lab.tesoros_recogidos)}/{len(lab.tesoros)} "
                            f"({regla}) y meta · tesoro {r['tesoro']:+d}, meta {r['salida']}")
        else:
            detalles.append(
                f"Objetivos: {lab.avance}/{len(lab.objetivos)} (+{r['objetivo']} c/u, "
                "±1 al acercarse)"
                + (f" · {lab.fuera_de_alcance} casillas fuera de alcance"
                   if lab.fuera_de_alcance else ""))
        if lab.usa_bateria:
            detalles.append(f"Batería: {lab.bateria}/{lab.capacidad_bateria} · "
                            "recarga en inicio/fin")
        if lab.usa_enemigo:
            detalles.append(f"Enemigo: {self._descripcion_enemigo()}")
        extras = (f", batería {r['bateria']}" if lab.usa_bateria else "") + (
            f", enemigo {r['enemigo']}" if lab.usa_enemigo else "")
        detalles.append(f"Premios: paso {r['paso']}, choque {r['obstaculo']}, "
                        f"lodo {r['lodo']}{extras}")
        return detalles

    def _dibujar_panel(self):
        ventana, fuentes = self.ventana, self.fuentes
        pygame.draw.rect(ventana, PANEL, (750, 20, 470, 780))
        pygame.draw.rect(ventana, (75, 75, 75), (750, 20, 470, 780), 1)
        escribir(ventana, fuentes, "cuerpo", "Agentes y parámetros", TEXTO, posicion=(770, 36))
        escribir(ventana, fuentes, "pequena",
                 f"Tablero actual: {self.laberinto.filas} × {self.laberinto.columnas}",
                 SECUNDARIO, posicion=(1052, 42))
        for indice, (modo, rectangulo) in enumerate(self.botones_modo.items()):
            self._boton(rectangulo, f"{indice + 1} · {NOMBRES_MODO[modo]}",
                        seleccionado=modo == self.modo)

        for indice, (nombre, (menos, campo, mas)) in enumerate(self.controles.items()):
            columna = indice // self.FILAS_CONTROLES
            escribir(ventana, fuentes, "pequena", ETIQUETAS[nombre], SECUNDARIO,
                     posicion=(770 + columna * 220, menos.y + 6))
            self._boton(menos, "−", fuente="cuerpo")
            self._boton(mas, "+", fuente="cuerpo")
            activo = nombre == self.campo_activo
            pygame.draw.rect(ventana, LIBRE, campo)
            pygame.draw.rect(ventana, RASTRO if activo else DESACTIVADO, campo, 2 if activo else 1)
            escribir(ventana, fuentes, "pequena", self.entradas[nombre], TEXTO,
                     centro=campo.center)

        escribir(ventana, fuentes, "pequena", "Velocidad", SECUNDARIO, posicion=(770, 596))
        for factor, rectangulo in self.botones_velocidad.items():
            self._boton(rectangulo, f"×{factor:g}", seleccionado=factor == self.velocidad)
        for nombre, (rectangulo, etiqueta) in self.botones.items():
            if nombre == "metodo":
                etiqueta = f"Método: {self.METODOS[self.metodo]}"
            elif nombre == "contexto":
                etiqueta = self._etiqueta_contexto()
                if not etiqueta:
                    continue
            self._boton(rectangulo, etiqueta, self._habilitado(nombre))

        escribir(ventana, fuentes, "pequena", "Parámetros activos", SECUNDARIO,
                 posicion=(770, 626))
        for indice, linea in enumerate(self._detalles()):
            escribir(ventana, fuentes, "pequena", linea, TEXTO, posicion=(770, 644 + indice * 16))
        if self.fase == self.ENTRENANDO:
            pygame.draw.rect(ventana, DESACTIVADO, (770, 740, 420, 6))
            pygame.draw.rect(ventana, RASTRO, (770, 740, int(420 * self.progreso / 100), 6))
        escribir(ventana, fuentes, "pequena", "Estado", SECUNDARIO, posicion=(770, 750))
        for indice, linea in enumerate(textwrap.wrap(self.mensaje, width=62)[:2]):
            escribir(ventana, fuentes, "pequena", linea, TEXTO, posicion=(770, 767 + indice * 16))

    def _dibujar_avisos(self):
        # las recompensas flotan hacia arriba y se desvanecen
        activos = []
        for aviso in self.avisos:
            aviso[2], aviso[3] = aviso[2] - 1, aviso[3] - 6
            if aviso[3] > 0:
                imagen = self.fuentes["cuerpo"].render(aviso[0], True, aviso[4])
                imagen.set_alpha(aviso[3])
                self.ventana.blit(imagen, (aviso[1] - imagen.get_width() // 2, aviso[2]))
                activos.append(aviso)
        self.avisos = activos
