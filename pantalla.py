# pantalla única para generar, entrenar y ejecutar los agentes
from pathlib import Path
import textwrap
import threading
import time

import pygame

from agente import EntrenamientoQ, entrenar_bellman
from cargador import seleccionar_y_configurar
from laberinto import (ACCIONES, Laberinto, MAXIMO_LADO, MAXIMO_TESOROS,
                       MINIMO_ATAJOS_ENEMIGO)
from limpiador import HOLGURA, Limpiador, TAMANOS

# paleta monocromática: el contraste comunica los estados, no el color
FONDO, LIBRE, PANEL = (9, 9, 9), (17, 17, 17), (13, 13, 13)
TEXTO, SECUNDARIO, DESACTIVADO = (238, 238, 238), (145, 145, 145), (65, 65, 65)
TRAZO, RASTRO, LODO = (218, 218, 218), (245, 111, 66), (29, 29, 29)
OBSTACULO = (78, 78, 78)
RECARGA, ENEMIGO = (80, 155, 210), (220, 76, 76)

# cada modo fija su método, los campos que muestra y las opciones que se alternan
MODOS = {
    "laberinto": {
        "nombre": "Laberinto", "metodo": "Bellman",
        "campos": ("filas", "columnas", "atajos", "lodo", "tesoros", "inicio_fila",
                   "inicio_columna", "fin_fila", "fin_columna", "pen_paso",
                   "pen_obstaculo", "pen_lodo", "pen_enemigo", "mov_enemigo", "gamma"),
        "opciones": ("enemigo", "tesoro_obligatorio"),
    },
    "limpiador": {
        "nombre": "Robot limpiador", "metodo": "Tabla Q",
        "campos": ("azar", "pen_paso", "pen_obstaculo", "pen_bateria", "alfa", "gamma",
                   "epsilon", "epsilon_min", "episodios"),
        "opciones": ("tamano", "ver_q"),
    },
}
# opciones de un clic: valores que recorren y texto del botón
OPCIONES = {
    "enemigo": ((False, True), lambda v: f"Enemigo: {'sí' if v else 'no'}"),
    "tesoro_obligatorio": ((True, False),
                           lambda v: f"Tesoro: {'obligatorio' if v else 'opcional'}"),
    "tamano": (TAMANOS, lambda v: f"Tablero: {v} × {v}"),
    # flechas con la acción de mayor q en cada casilla (no cambia el entorno)
    "ver_q": ((True, False), lambda v: f"Valores Q: {'visibles' if v else 'ocultos'}"),
}
# botones que solo existen en un modo (comparten lugar en el panel)
BOTONES_DE_MODO = {"ruta": "laberinto", "ver": "limpiador"}
# símbolo de cada acción, en el orden de ACCIONES
FLECHAS = ("↑", "↓", "←", "→")
# episodios de la tabla q que se proponen para cada tamaño de la sala
EPISODIOS_TAMANO = {5: 2000, 7: 4000, 9: 8000}
# nombre del campo: (etiqueta, valor inicial)
PARAMETROS = {
    "filas": ("Filas", 11), "columnas": ("Columnas", 11), "atajos": ("Atajos %", 10),
    "lodo": ("Lodo", 20), "tesoros": ("Tesoros", 2),
    "inicio_fila": ("Inicio fila", 1), "inicio_columna": ("Inicio col.", 1),
    "fin_fila": ("Fin fila", 11), "fin_columna": ("Fin col.", 11),
    "pen_paso": ("Pen. paso", 1), "pen_obstaculo": ("Pen. choque", 10),
    "pen_lodo": ("Pen. lodo", 2), "pen_bateria": ("Pen. batería", 200),
    "pen_enemigo": ("Pen. enemigo", 200), "mov_enemigo": ("Patrulla", 6),
    # α, γ y ε van en % porque los campos son enteros
    "alfa": ("α (%)", 50), "gamma": ("γ (%)", 99), "epsilon": ("ε inicial (%)", 100),
    "epsilon_min": ("ε mínimo (%)", 0), "episodios": ("Episodios", EPISODIOS_TAMANO[5]),
    # pasos de más sobre la casilla más cercana entre los que se sortea la siguiente
    "azar": ("Azar (pasos)", HOLGURA),
}
HIPERPARAMETROS = ("alfa", "gamma", "epsilon", "epsilon_min", "episodios")
# campos que cambian las reglas sin cambiar el tablero
REGLAS = ("pen_paso", "pen_obstaculo", "pen_lodo", "pen_bateria", "pen_enemigo",
          "mov_enemigo", "azar")
RESULTADOS = {"salida": "Salida alcanzada", "bateria": "Batería agotada",
              "enemigo": "El enemigo atrapó al agente",
              None: "Límite de movimientos alcanzado"}


def es_circuito(ruta):
    # una ruta de ida y vuelta repite al volver la segunda casilla al final
    return len(ruta) > 2 and ruta[1] != ruta[-1]


def describir_ruta(ruta):
    if len(ruta) == 1:
        return "quieto"
    if es_circuito(ruta):
        return f"circuito de {len(ruta)} casillas"
    return f"ida y vuelta por {len(ruta) // 2 + 1} casillas"


def escribir(superficie, fuentes, tipo, mensaje, color, centro=None, posicion=None):
    imagen = fuentes[tipo].render(mensaje, True, color)
    superficie.blit(imagen, imagen.get_rect(center=centro) if centro else posicion)


class PantallaJuego:
    INICIAL, ENTRENANDO, LISTO, EJECUTANDO, FINALIZADO, APRENDIENDO = range(6)
    TODAS = tuple(range(6))
    # a ×100 y ×1000 se juegan muchos pasos por cuadro (para avanzar episodios)
    VELOCIDADES = (0.5, 1, 2, 5, 10, 100, 1000)
    MAXIMO_PASOS_CUADRO = 2000
    FILAS_CONTROLES = 8
    PASOS_PARAMETRO = {"episodios": 500}
    # segundos por movimiento a velocidad ×1
    INTERVALO_BASE = .35

    def __init__(self, ventana, fuentes):
        self.ventana, self.fuentes = ventana, fuentes
        self.modo = "laberinto"
        self.opciones = {nombre: valores[0] for nombre, (valores, _) in OPCIONES.items()}
        # premios de tesoro y meta que trae un mapa cargado
        self.recompensas_mapa = {}
        self.agente, self.fase, self.progreso = None, self.INICIAL, 0
        self.version_entrenamiento = 0
        self.velocidad = 1
        self.parametros = {nombre: valor for nombre, (_, valor) in PARAMETROS.items()}
        self.campo_activo, self.reemplazar_entrada = None, False
        # casillas de la ruta del enemigo mientras se eligen con clics
        self.trazando = None
        # q-learning en curso o terminado (tabla y curvas) y la curva del anterior
        self.entrenamiento, self.curva_anterior, self.pausado = None, None, False
        self._refrescar_entradas()
        self._crear_botones()
        self._generar()

    def _crear_botones(self):
        self.botones = {
            "generar": (pygame.Rect(770, 500, 140, 36), "Generar"),
            "cargar": (pygame.Rect(920, 500, 140, 36), "Cargar archivo"),
            "entrenar": (pygame.Rect(1070, 500, 140, 36), "Entrenar"),
            "ejecutar": (pygame.Rect(770, 546, 140, 36), "Ejecutar"),
            "reiniciar": (pygame.Rect(920, 546, 140, 36), "Reiniciar"),
            # sus textos dependen de la fase (ver _etiqueta)
            "ruta": (pygame.Rect(770, 456, 215, 30), ""),
            "ver": (pygame.Rect(770, 456, 215, 30), ""),
        }
        self.botones_modo = {modo: pygame.Rect(770 + i * 225, 72, 215, 34)
                             for i, modo in enumerate(MODOS)}
        self.botones_velocidad = {factor: pygame.Rect(850 + i * 48, 592, 44, 24)
                                  for i, factor in enumerate(self.VELOCIDADES)}

    @property
    def _config(self):
        return MODOS[self.modo]

    @property
    def botones_opcion(self):
        return {nombre: pygame.Rect(770 + i * 225, 420, 215, 30)
                for i, nombre in enumerate(self._config["opciones"])}

    @property
    def controles(self):
        # cada campo del modo tiene botón −, campo editable y botón +
        controles = {}
        for indice, nombre in enumerate(self._config["campos"]):
            columna, fila = divmod(indice, self.FILAS_CONTROLES)
            x, y = 877 + columna * 220, 120 + fila * 34
            controles[nombre] = (pygame.Rect(x, y, 25, 28), pygame.Rect(x + 28, y, 35, 28),
                                 pygame.Rect(x + 66, y, 25, 28))
        return controles

    # ---------- eventos ----------

    def _habilitado(self, nombre):
        if BOTONES_DE_MODO.get(nombre, self.modo) != self.modo:
            return False
        if nombre == "ruta" and not self.opciones["enemigo"]:
            return False
        fases = {
            "generar": self.TODAS, "cargar": self.TODAS, "ver_q": self.TODAS,
            "entrenar": (self.INICIAL, self.FINALIZADO, self.APRENDIENDO),
            "ejecutar": (self.LISTO,), "reiniciar": (self.FINALIZADO,),
            "ver": (self.INICIAL, self.LISTO, self.FINALIZADO, self.APRENDIENDO),
        }
        # las opciones cambian el entorno: no mientras se entrena o se ejecuta
        detenido = (self.INICIAL, self.LISTO, self.FINALIZADO)
        return self.fase in fases.get(nombre, detenido)

    def procesar_evento(self, evento):
        if evento.type == pygame.KEYDOWN and self.campo_activo:
            self._procesar_tecla(evento)
            return
        if evento.type != pygame.MOUSEBUTTONDOWN or evento.button != 1:
            return
        self._confirmar_campo()
        acciones = {
            "generar": self._generar, "cargar": self._cargar,
            "entrenar": self._iniciar_entrenamiento, "ejecutar": self._ejecutar,
            "reiniciar": self._reiniciar, "ruta": self._accion_ruta,
            "ver": self._accion_ver,
        }
        clic = evento.pos
        for nombre, (rectangulo, _) in self.botones.items():
            if rectangulo.collidepoint(clic) and self._habilitado(nombre):
                return acciones[nombre]()
        for nombre, rectangulo in self.botones_opcion.items():
            if rectangulo.collidepoint(clic) and self._habilitado(nombre):
                return self._alternar_opcion(nombre)
        for factor, rectangulo in self.botones_velocidad.items():
            if rectangulo.collidepoint(clic):
                self.velocidad = factor
                return
        for modo, rectangulo in self.botones_modo.items():
            if rectangulo.collidepoint(clic) and modo != self.modo:
                return self._cambiar_modo(modo)
        for nombre, (menos, campo, mas) in self.controles.items():
            if campo.collidepoint(clic):
                self.campo_activo, self.reemplazar_entrada = nombre, True
                return
            for rectangulo, cambio in ((menos, -1), (mas, 1)):
                if rectangulo.collidepoint(clic):
                    paso = self.PASOS_PARAMETRO.get(nombre, 1)
                    return self._fijar_parametro(nombre, self.parametros[nombre] + cambio * paso)
        if self.trazando is not None:
            self._clic_en_tablero(clic)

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

    # ---------- parámetros ----------

    def _refrescar_entradas(self):
        self.entradas = {n: str(v) for n, v in self.parametros.items()}

    def _acotar(self, nombre, valor):
        minimo, maximo = self._limites_parametro(nombre)
        self.parametros[nombre] = max(minimo, min(maximo, valor))

    def _fijar_parametro(self, nombre, valor):
        self._acotar(nombre, valor)
        self._normalizar_parametros()
        self._refrescar_entradas()
        if nombre in HIPERPARAMETROS:
            self.mensaje = "Hiperparámetros actualizados; pulsa Entrenar."
        elif nombre in REGLAS:
            # las reglas se aplican al tablero actual sin perderlo
            self._aplicar_reglas("Reglas actualizadas; pulsa Entrenar.")
        else:
            self.mensaje = "Parámetros modificados; pulsa Generar."

    def _limites_parametro(self, nombre):
        p = self.parametros
        # todas las casillas menos inicio y fin
        disponibles = p["filas"] * p["columnas"] - 2
        limites = {
            "filas": (2, MAXIMO_LADO), "columnas": (2, MAXIMO_LADO),
            "atajos": (MINIMO_ATAJOS_ENEMIGO if self.opciones["enemigo"] else 0, 100),
            "lodo": (0, disponibles - p["tesoros"]),
            "tesoros": (0, min(MAXIMO_TESOROS, disponibles - p["lodo"])),
            "inicio_fila": (1, p["filas"]), "inicio_columna": (1, p["columnas"]),
            "fin_fila": (1, p["filas"]), "fin_columna": (1, p["columnas"]),
            "pen_paso": (1, 99), "pen_obstaculo": (1, 999), "pen_lodo": (1, 99),
            "pen_bateria": (1, 999), "pen_enemigo": (1, 999),
            "mov_enemigo": (1, 40), "alfa": (1, 100), "gamma": (0, 100),
            "epsilon": (0, 100), "epsilon_min": (0, 100), "episodios": (100, 50000),
            "azar": (0, 20),
        }
        minimo, maximo = limites[nombre]
        return minimo, max(minimo, maximo)

    def _normalizar_parametros(self):
        # mantiene inicio, fin, lodo, tesoros y atajos válidos tras cualquier cambio
        p = self.parametros
        for nombre in ("inicio_fila", "inicio_columna", "fin_fila", "fin_columna",
                       "tesoros", "lodo", "atajos"):
            self._acotar(nombre, p[nombre])
        inicio = (p["inicio_fila"], p["inicio_columna"])
        if inicio == (p["fin_fila"], p["fin_columna"]):
            esquina = (p["filas"], p["columnas"])
            p["fin_fila"], p["fin_columna"] = esquina if inicio != esquina else (1, 1)

    # ---------- construcción del entorno ----------

    def _recompensas(self):
        # penalizaciones de los campos del modo; un mapa cargado trae tesoro y meta
        recompensas = {nombre[4:]: -self.parametros[nombre]
                       for nombre in self._config["campos"] if nombre.startswith("pen_")}
        recompensas.update((clave, self.recompensas_mapa[clave])
                           for clave in ("tesoro", "salida") if clave in self.recompensas_mapa)
        return recompensas

    def _reglas(self):
        # reglas comunes a un tablero generado, cargado o rehecho
        if self.modo == "limpiador":
            return {"recompensas": self._recompensas(), "holgura": self.parametros["azar"]}
        return {"recompensas": self._recompensas(),
                "tesoro_obligatorio": self.opciones["tesoro_obligatorio"],
                "enemigo": self.opciones["enemigo"],
                "pasos_enemigo": self.parametros["mov_enemigo"]}

    def _construir(self, fabrica, mensaje):
        # crea el entorno; si las reglas no lo permiten se conserva el anterior
        try:
            entorno = fabrica()
        except ValueError as error:
            self.mensaje = str(error)
            return False
        self.entorno, self.trazando = entorno, None
        if self.modo == "laberinto":
            # los campos reflejan el tablero (importa en un mapa cargado)
            self.parametros.update(
                filas=entorno.filas, columnas=entorno.columnas, lodo=len(entorno.lodo),
                tesoros=len(entorno.tesoros), inicio_fila=entorno.inicio[0] + 1,
                inicio_columna=entorno.inicio[1] + 1, fin_fila=entorno.salida[0] + 1,
                fin_columna=entorno.salida[1] + 1)
            self._refrescar_entradas()
        self._aceptar_nuevo_entorno(mensaje)
        return True

    def _generar(self, mensaje="Tablero generado."):
        self.recompensas_mapa = {}
        if self.modo == "limpiador":
            fabrica = lambda: Limpiador(self.opciones["tamano"], **self._reglas())
        else:
            p = self.parametros
            fabrica = lambda: Laberinto(
                filas=p["filas"], columnas=p["columnas"],
                inicio=(p["inicio_fila"] - 1, p["inicio_columna"] - 1),
                salida=(p["fin_fila"] - 1, p["fin_columna"] - 1),
                aperturas=p["atajos"], cantidad_lodo=p["lodo"],
                cantidad_tesoros=p["tesoros"], **self._reglas())
        self._construir(fabrica, mensaje)

    def _aplicar_reglas(self, mensaje):
        # mismo tablero con las reglas actuales (y el mismo orden o patrulla si se puede)
        self._construir(lambda: self.entorno.rehacer(**self._reglas()), mensaje)

    def _cargar(self):
        try:
            resultado = seleccionar_y_configurar()
        except (OSError, UnicodeError, ValueError, RuntimeError) as error:
            self.mensaje = f"No se pudo cargar: {error}"
            return
        if resultado is None:
            return
        ruta, cuadricula, mapeo, paredes, recompensas = resultado
        # un mapa siempre se abre como laberinto, con las recompensas que traiga
        anterior = self.modo, self.recompensas_mapa, dict(self.parametros)
        self.modo, self.recompensas_mapa = "laberinto", recompensas or {}
        for clave in ("paso", "lodo", "obstaculo") if recompensas else ():
            self._acotar(f"pen_{clave}", -recompensas[clave])
        if not self._construir(lambda: Laberinto.desde_cuadricula(
                cuadricula, mapeo, paredes, **self._reglas()), Path(ruta).name):
            self.modo, self.recompensas_mapa, self.parametros = anterior
            self._refrescar_entradas()
            self.mensaje = f"No se pudo usar {Path(ruta).name}: {self.mensaje}"

    def _aceptar_nuevo_entorno(self, mensaje):
        # cualquier cambio del entorno invalida el entrenamiento anterior; su curva
        # queda en gris para comparar con el siguiente
        entrenamiento, self.entrenamiento = self.entrenamiento, None
        if entrenamiento is not None and entrenamiento.retornos:
            self.curva_anterior = (list(entrenamiento.retornos),
                                   list(entrenamiento.epsilons),
                                   self._resumen_hiperparametros(entrenamiento))
        self.version_entrenamiento += 1
        self.agente, self.fase, self.progreso = None, self.INICIAL, 0
        self.mensaje = mensaje
        self._actualizar_geometria()
        self._colocar_en_inicio()

    def _cambiar_modo(self, modo):
        self.modo = modo
        self._normalizar_parametros()
        self._refrescar_entradas()
        self._generar(f"Modo {self._config['nombre']} · método {self._config['metodo']}.")

    def _alternar_opcion(self, nombre):
        valores, etiqueta = OPCIONES[nombre]
        valor = valores[(valores.index(self.opciones[nombre]) + 1) % len(valores)]
        self.opciones[nombre] = valor
        if nombre == "ver_q":
            return
        if nombre == "tamano":
            self._acotar("episodios", EPISODIOS_TAMANO[valor])
            self._refrescar_entradas()
            self._generar(f"{etiqueta(valor)}; pulsa Entrenar.")
        else:
            self._normalizar_parametros()
            self._refrescar_entradas()
            self._aplicar_reglas(f"{etiqueta(valor)}; pulsa Entrenar.")

    # ---------- ruta del enemigo elegida con clics ----------

    def _accion_ruta(self):
        if self.trazando is not None:
            return self._terminar_ruta()
        self._aceptar_nuevo_entorno(
            "Haz clic en la casilla donde empieza el enemigo y luego en casillas "
            "contiguas de su ruta.")
        self.trazando = []

    def _clic_en_tablero(self, punto):
        casilla = ((punto[1] - self.origen_y) // self.lado,
                   (punto[0] - self.origen_x) // self.lado)
        if not self.entorno.dentro(casilla):
            return
        trazo = self.trazando
        if trazo and casilla == trazo[-1]:
            trazo.pop()
        elif len(trazo) > 2 and casilla == trazo[0]:
            return self._terminar_ruta(cerrada=True)
        else:
            error = self.entorno.error_en_ruta(trazo + [casilla])
            if error:
                self.mensaje = error
                return
            trazo.append(casilla)
        self.mensaje = (f"Ruta: {len(trazo)} casillas. Clic en la última la quita y en "
                        "la primera cierra el circuito.")

    def _terminar_ruta(self, cerrada=False):
        # ruta abierta: ida y vuelta; si no es válida se sigue trazando
        celdas = self.trazando
        if not celdas:
            self.trazando = None
            self.mensaje = "Ruta vacía: se mantiene la patrulla anterior."
            return
        try:
            ruta = self.entorno.ruta_desde_celdas(celdas, cerrada)
        except ValueError as error:
            self.mensaje = str(error)
            return
        fila, columna = celdas[0]
        aviso = ("" if self.entorno.patrulla_segura(ruta)
                 else " Ojo: impide alcanzar algún tesoro o la meta.")
        self._construir(lambda: self.entorno.rehacer(ruta_enemigo=ruta, **self._reglas()),
                        f"Enemigo en fila {fila + 1}, col. {columna + 1}: "
                        f"{describir_ruta(ruta)}.{aviso}")

    # ---------- entrenamiento y ejecución ----------

    def _hiperparametros(self):
        p = self.parametros
        hiperparametros = {"gamma": p["gamma"] / 100}
        if self.modo == "limpiador":
            hiperparametros.update(
                episodios=p["episodios"], alfa=p["alfa"] / 100, epsilon=p["epsilon"] / 100,
                epsilon_minimo=min(p["epsilon_min"], p["epsilon"]) / 100)
        return hiperparametros

    @staticmethod
    def _resumen_hiperparametros(entrenamiento):
        agente = entrenamiento.agente
        return (f"α {agente.alfa:.2f} · γ {agente.gamma:.2f} · ε {entrenamiento.epsilon_inicial:.2f}"
                f"→{entrenamiento.epsilon_minimo:.2f} · {entrenamiento.episodios} ep.")

    def _iniciar_entrenamiento(self):
        if self.fase == self.APRENDIENDO:
            # completa en segundo plano, con la misma tabla, lo que se estaba mostrando
            self.fase, self.mensaje = self.ENTRENANDO, "Completando el entrenamiento…"
            return self._lanzar(self.entrenamiento.completar)
        if self.trazando is not None:
            self._terminar_ruta()
            if self.trazando is not None:
                return
        self._aceptar_nuevo_entorno("Entrenando…")
        self.fase = self.ENTRENANDO
        # se entrena sobre una copia para no mover el agente visible
        copia, hiperparametros = self.entorno.clonar(), self._hiperparametros()
        if self.modo == "limpiador":
            self.entrenamiento = EntrenamientoQ(copia, **hiperparametros)
            self._lanzar(self.entrenamiento.completar)
        else:
            self._lanzar(lambda informar: entrenar_bellman(
                copia, informar_progreso=informar, **hiperparametros))

    def _lanzar(self, trabajo):
        threading.Thread(target=self._trabajo_entrenamiento,
                         args=(trabajo, self.version_entrenamiento), daemon=True).start()

    def _trabajo_entrenamiento(self, trabajo, version):
        # hilo de fondo; si el entorno cambió mientras tanto, el resultado se descarta
        def informar_progreso(valor):
            if version == self.version_entrenamiento:
                self.progreso = valor

        try:
            agente = trabajo(informar_progreso)
        except (ValueError, MemoryError) as error:
            if version == self.version_entrenamiento:
                self.fase, self.mensaje = self.INICIAL, f"No se pudo entrenar: {error}"
            return
        if version == self.version_entrenamiento:
            self._fin_entrenamiento(agente)

    def _accion_ver(self):
        # q-learning a la vista: cada acción se juega en el tablero visible
        if self.fase == self.APRENDIENDO:
            self.pausado = not self.pausado
            self.ultimo_movimiento = time.monotonic()
            return
        self._aceptar_nuevo_entorno(
            "Aprendiendo a la vista. Pausa para leer cada actualización; "
            "Completar termina el resto en segundo plano.")
        self.entrenamiento = EntrenamientoQ(self.entorno, **self._hiperparametros())
        self.fase, self.pausado = self.APRENDIENDO, False

    def _fin_entrenamiento(self, agente):
        resultado, pasos, puntos = agente.evaluacion
        textos = {"salida": f"llega a la meta en {pasos} pasos ({puntos} pts)",
                  "bateria": f"se queda sin batería tras {pasos} pasos",
                  "enemigo": f"el enemigo lo atrapa tras {pasos} pasos",
                  None: f"no termina en {pasos} pasos"}
        if agente.metodo == "tabla_q":
            resumen = (f"Tabla Q: {agente.estados_visitados:,} estados visitados, "
                       f"{agente.episodios_exitosos}/{self.entrenamiento.episodios} "
                       "episodios exitosos.")
        else:
            resumen = f"Bellman: {agente.total_estados:,} estados, {agente.barridos:,} barridos."
        self.agente, self.fase, self.progreso = agente, self.LISTO, 100
        self._colocar_en_inicio()
        self.mensaje = f"{resumen} Política (ε = 0): {textos[resultado]}."

    def _ejecutar(self):
        self._colocar_en_inicio()
        self.fase = self.EJECUTANDO

    def _reiniciar(self):
        self._colocar_en_inicio()
        self.fase = self.LISTO

    def _colocar_en_inicio(self):
        self.estado = self.entorno.reiniciar()
        self.rastro, self.avisos = [self.entorno.posicion], []
        self.ultimo_movimiento = time.monotonic()

    def actualizar(self):
        # juega los pasos que tocan según la velocidad: de la ejecución o del aprendizaje
        activo = self.fase == self.EJECUTANDO or (self.fase == self.APRENDIENDO
                                                  and not self.pausado)
        if not activo:
            return
        ahora = time.monotonic()
        pasos = min(int((ahora - self.ultimo_movimiento) * self.velocidad
                        / self.INTERVALO_BASE), self.MAXIMO_PASOS_CUADRO)
        if pasos <= 0:
            return
        self.ultimo_movimiento = ahora
        paso = self._paso_aprendizaje if self.fase == self.APRENDIENDO else self._paso_ejecucion
        for _ in range(pasos):
            paso()
            if self.fase not in (self.EJECUTANDO, self.APRENDIENDO):
                break

    def _paso_ejecucion(self):
        # visualización: ε = 0 y sin actualizar la tabla
        entorno = self.entorno
        accion = self.agente.elegir_accion(self.estado, explorar=False)
        self.estado, recompensa, terminado = entorno.mover(accion)
        self.rastro.append(entorno.posicion)
        self._aviso(recompensa, entorno.posicion)
        if terminado or entorno.pasos >= entorno.limite_pasos:
            self.fase = self.FINALIZADO
            self.mensaje = (f"{RESULTADOS[entorno.resultado]} · {entorno.pasos} pasos · "
                            f"{entorno.puntuacion} puntos")

    def _paso_aprendizaje(self):
        # una acción ε-greedy con su actualización de q; el rastro es el del episodio
        paso = self.entrenamiento.paso()
        self._aviso(paso.recompensa, paso.casilla)
        if paso.fin_episodio:
            self.rastro = [self.entorno.posicion]
        else:
            self.rastro.append(paso.casilla)
        if self.entrenamiento.terminado:
            self._fin_entrenamiento(self.entrenamiento.finalizar())

    def _aviso(self, recompensa, casilla):
        # número flotante con la recompensa del paso (a velocidades legibles)
        if self.velocidad <= 10:
            cx, cy = self._centro(casilla)
            self.avisos.append([f"{recompensa:+d}", cx, cy - self.lado // 2, 255,
                                SECUNDARIO if recompensa < 0 else TEXTO])

    # ---------- dibujo ----------

    def _actualizar_geometria(self):
        # tablero centrado en 700 × 700 px; el limpiador deja abajo lugar para la gráfica
        ancho, alto = 700, (460 if self.modo == "limpiador" else 700)
        entorno = self.entorno
        self.lado = max(20, min(64, ancho // entorno.columnas, alto // entorno.filas))
        self.origen_x = 30 + (ancho - entorno.columnas * self.lado) // 2
        self.origen_y = 50 + (alto - entorno.filas * self.lado) // 2

    def _esquina(self, casilla):
        return (self.origen_x + casilla[1] * self.lado, self.origen_y + casilla[0] * self.lado)

    def _centro(self, casilla):
        x, y = self._esquina(casilla)
        return x + self.lado // 2, y + self.lado // 2

    def _marco(self, casilla, color, margen, grosor=2):
        # cuadro interior de una casilla
        x, y = self._esquina(casilla)
        pygame.draw.rect(self.ventana, color,
                         (x + margen, y + margen, self.lado - 2 * margen, self.lado - 2 * margen),
                         grosor)

    @property
    def agente_q(self):
        # agente de la tabla q en curso o ya entrenada (None si aún no hay tabla)
        return self.entrenamiento.agente if self.entrenamiento else None

    def dibujar(self):
        self.ventana.fill(FONDO)
        self._dibujar_tablero()
        if self.modo == "limpiador":
            if self.opciones["ver_q"] and self.agente_q:
                self._dibujar_valores_q()
            self._dibujar_curvas()
        self._dibujar_patrulla()
        self._dibujar_agentes()
        self._dibujar_panel()
        self._dibujar_avisos()

    def _valores_en(self, casilla):
        # fila de la tabla q en esa casilla para el objetivo actual, con la batería que
        # tendría el robot al llegar (o la más cercana que ya tenga valores)
        entorno, agente = self.entorno, self.agente_q
        avance, celda, _ = entorno.estado_en(casilla)
        distancia = entorno.distancias(entorno.posicion)[casilla]
        llegada = (entorno.capacidad_bateria if casilla in entorno.recargas
                   else max(0, entorno.bateria - distancia))
        filas = [agente.valores((avance, celda, b)) for b in range(entorno.capacidad_bateria + 1)]
        con_valor = [b for b, fila in enumerate(filas) if fila.any()]
        if not con_valor:
            return filas[llegada]
        return filas[min(con_valor, key=lambda b: abs(b - llegada))]

    def _dibujar_valores_q(self):
        # en cada casilla, la acción de mayor q y su valor para el objetivo actual;
        # un punto hueco indica que esas filas de la tabla siguen en cero
        entorno, lado = self.entorno, self.lado
        largo = max(5, lado // 4)
        escribir(self.ventana, self.fuentes, "mini",
                 "Flechas: acción de mayor Q en cada casilla para el objetivo actual · "
                 "○ = fila aún en cero", DESACTIVADO, posicion=(30, 514))
        for casilla in entorno.casillas:
            valores = self._valores_en(casilla)
            cx, cy = self._centro(casilla)
            if not valores.any():
                pygame.draw.circle(self.ventana, DESACTIVADO, (cx, cy), max(2, lado // 12), 1)
                continue
            df, dc = ACCIONES[int(valores.argmax())]
            punta = cx + dc * largo, cy + df * largo
            pygame.draw.line(self.ventana, SECUNDARIO, (cx - dc * largo, cy - df * largo),
                             punta, 2)
            ala = max(3, largo // 2)
            pygame.draw.polygon(self.ventana, SECUNDARIO, (
                (punta[0] + dc * ala, punta[1] + df * ala),
                (punta[0] - df * ala, punta[1] - dc * ala),
                (punta[0] + df * ala, punta[1] + dc * ala)))
            if lado >= 40:
                x, y = self._esquina(casilla)
                escribir(self.ventana, self.fuentes, "mini", f"{valores.max():.1f}",
                         DESACTIVADO, posicion=(x + 3, y + 2))

    def _dibujar_curvas(self):
        # recompensa por episodio (media móvil) y ε del entrenamiento actual; la curva
        # del anterior, en gris, sirve para comparar α, γ y ε
        ventana, fuentes = self.ventana, self.fuentes
        marco = pygame.Rect(80, 558, 630, 190)
        escribir(ventana, fuentes, "pequena",
                 "Aprendizaje: recompensa por episodio (media móvil) y ε", SECUNDARIO,
                 posicion=(30, 534))
        pygame.draw.rect(ventana, (35, 35, 35), marco, 1)
        actual = self.entrenamiento
        series = []
        if self.curva_anterior:
            series.append((*self.curva_anterior, DESACTIVADO))
        if actual and actual.retornos:
            series.append((list(actual.retornos), list(actual.epsilons),
                           self._resumen_hiperparametros(actual), RASTRO))
        if not series:
            escribir(ventana, fuentes, "pequena", "Entrena para ver cómo aprende la tabla Q.",
                     DESACTIVADO, centro=marco.center)
            return
        episodios = max([len(r) for r, _, _, _ in series]
                        + [actual.episodios if actual else 0])
        suavizadas = [(self._media_movil(r), e, texto, color) for r, e, texto, color in series]
        minimo = min(min(m) for m, _, _, _ in suavizadas)
        maximo = max(max(m) for m, _, _, _ in suavizadas)
        alto = max(maximo - minimo, 1e-9)

        def punto(indice, valor, escala=None):
            x = marco.left + marco.width * indice / max(1, episodios - 1)
            fraccion = (valor - minimo) / alto if escala is None else valor
            return x, marco.bottom - marco.height * fraccion

        for media, epsilons, texto, color in suavizadas:
            paso = max(1, len(media) // marco.width)
            puntos = [punto(i, media[i]) for i in range(0, len(media), paso)]
            if len(puntos) > 1:
                pygame.draw.lines(ventana, color, False, puntos, 2)
        # ε del entrenamiento más reciente (escala 0 a 1, eje derecho)
        epsilons = suavizadas[-1][1]
        paso = max(1, len(epsilons) // marco.width)
        puntos = [punto(i, epsilons[i], escala=1) for i in range(0, len(epsilons), paso)]
        if len(puntos) > 1:
            pygame.draw.lines(ventana, RECARGA, False, puntos, 1)
        for valor, y in ((maximo, marco.top), (minimo, marco.bottom - 12)):
            escribir(ventana, fuentes, "mini", f"{valor:.0f}", SECUNDARIO, posicion=(30, y))
        escribir(ventana, fuentes, "mini", "ε 1", RECARGA, posicion=(marco.right + 4, marco.top))
        escribir(ventana, fuentes, "mini", "0", RECARGA,
                 posicion=(marco.right + 4, marco.bottom - 12))
        escribir(ventana, fuentes, "mini", f"episodio 1 … {episodios}", SECUNDARIO,
                 posicion=(marco.left, marco.bottom + 4))
        for indice, (_, _, texto, color) in enumerate(reversed(suavizadas)):
            nombre = "actual" if color == RASTRO else "anterior"
            escribir(ventana, fuentes, "mini", f"— {nombre}: {texto}", color,
                     posicion=(marco.left + 200, marco.bottom + 4 + indice * 13))

    @staticmethod
    def _media_movil(valores):
        # promedio de los últimos episodios para que la tendencia se lea entre el ruido
        ventana = max(1, len(valores) // 40)
        acumulado, medias = 0.0, []
        for indice, valor in enumerate(valores):
            acumulado += valor
            if indice >= ventana:
                acumulado -= valores[indice - ventana]
            medias.append(acumulado / min(indice + 1, ventana))
        return medias

    def _dibujar_tablero(self):
        entorno, lado, ventana = self.entorno, self.lado, self.ventana
        recorridas = set(self.rastro[:-1])
        tesoros = set(entorno.tesoros) - entorno.tesoros_recogidos
        for casilla in entorno.casillas:
            x, y = self._esquina(casilla)
            cx, cy = self._centro(casilla)
            color = (OBSTACULO if casilla in entorno.obstaculos
                     else LODO if casilla in entorno.lodo else LIBRE)
            pygame.draw.rect(ventana, color, (x + 1, y + 1, lado - 2, lado - 2))
            pygame.draw.rect(ventana, (35, 35, 35), (x, y, lado, lado), 1)
            if casilla in entorno.recargas:
                # recarga: cuadro azul con una cruz
                m = max(3, lado // 8)
                self._marco(casilla, RECARGA, m)
                pygame.draw.line(ventana, RECARGA, (cx, y + m + 3), (cx, y + lado - m - 3), 2)
                pygame.draw.line(ventana, RECARGA, (x + m + 3, cy), (x + lado - m - 3, cy), 2)
            if casilla in recorridas:
                marca = max(3, lado // 9)
                pygame.draw.rect(ventana, RASTRO, (cx - marca // 2, cy - marca // 2, marca, marca))
            if casilla == entorno.salida:
                self._marco(casilla, TRAZO, max(4, lado // 5))
            elif casilla in tesoros:
                # tesoro: rombo con un punto
                r = max(5, lado // 3)
                pygame.draw.polygon(ventana, TRAZO, ((cx, cy - r), (cx + r, cy),
                                                     (cx, cy + r), (cx - r, cy)), 2)
                pygame.draw.circle(ventana, TRAZO, (cx, cy), max(2, lado // 18))
            elif casilla in entorno.lodo:
                # lodo: rayas diagonales
                for d in range(max(5, lado // 5), lado - 4, max(6, lado // 4)):
                    pygame.draw.line(ventana, SECUNDARIO, (x + d, y + lado - 5),
                                     (x + min(lado - 4, d + lado // 5), y + 5), 1)
            elif casilla in entorno.obstaculos:
                m = max(4, lado // 5)
                pygame.draw.line(ventana, TRAZO, (x + m, y + m), (x + lado - m, y + lado - m), 2)
                pygame.draw.line(ventana, TRAZO, (x + lado - m, y + m), (x + m, y + lado - m), 2)
        for (f1, c1), (f2, c2) in entorno.paredes:
            # pared vertical entre columnas u horizontal entre filas
            x, y = self._esquina((max(f1, f2), max(c1, c2)))
            fin = (x, y + lado) if f1 == f2 else (x + lado, y)
            pygame.draw.line(ventana, TRAZO, (x, y), fin, 3)
        pygame.draw.rect(ventana, TRAZO, (self.origen_x, self.origen_y,
                                          entorno.columnas * lado, entorno.filas * lado), 3)
        if entorno.casilla_objetivo is not None and not entorno.terminado:
            # marco naranja en la siguiente casilla que debe limpiar el robot
            self._marco(entorno.casilla_objetivo, RASTRO, max(2, lado // 10))

    def _dibujar_patrulla(self):
        # línea roja con la ruta del enemigo (o la que se está trazando)
        trazando = self.trazando is not None
        ruta = self.trazando if trazando else self.entorno.ruta_enemigo
        if not ruta:
            return
        puntos = [self._centro(c) for c in ruta]
        if len(puntos) > 1:
            pygame.draw.lines(self.ventana, ENEMIGO, not trazando and es_circuito(ruta),
                              puntos, 2 if trazando else 1)
        for punto in puntos:
            pygame.draw.circle(self.ventana, ENEMIGO, punto, max(2, self.lado // 14))
        if trazando:
            # la primera casilla es donde empieza el enemigo
            self._marco(ruta[0], ENEMIGO, max(3, self.lado // 8))

    def _dibujar_agentes(self):
        cx, cy = self._centro(self.entorno.posicion)
        radio = max(6, min(18, self.lado // 3))
        pygame.draw.circle(self.ventana, FONDO, (cx, cy), radio)
        pygame.draw.circle(self.ventana, TEXTO, (cx, cy), radio, 2)
        punta = max(4, radio // 2)
        pygame.draw.polygon(self.ventana, TEXTO, ((cx - punta // 2, cy - punta),
                                                  (cx + punta, cy),
                                                  (cx - punta // 2, cy + punta)))
        if self.entorno.posicion_enemigo is not None and self.trazando is None:
            ex, ey = self._centro(self.entorno.posicion_enemigo)
            r = max(6, min(17, self.lado // 3))
            pygame.draw.circle(self.ventana, ENEMIGO, (ex, ey), r, 2)
            for signo in (1, -1):
                pygame.draw.line(self.ventana, ENEMIGO, (ex - r // 2, ey - signo * r // 2),
                                 (ex + r // 2, ey + signo * r // 2), 2)

    def _boton(self, rectangulo, etiqueta, habilitado=True, seleccionado=False,
               fuente="pequena"):
        # botón con borde; se invierte al pasar el ratón y se oscurece si está elegido
        sobre = habilitado and rectangulo.collidepoint(pygame.mouse.get_pos())
        fondo = TEXTO if sobre else (DESACTIVADO if seleccionado else PANEL)
        pygame.draw.rect(self.ventana, fondo, rectangulo)
        pygame.draw.rect(self.ventana, TEXTO if habilitado else DESACTIVADO, rectangulo, 1)
        color = FONDO if sobre else (TEXTO if habilitado else DESACTIVADO)
        escribir(self.ventana, self.fuentes, fuente, etiqueta, color, centro=rectangulo.center)

    def _detalles(self):
        # líneas de texto con las reglas y el estado actual
        entorno, p, r = self.entorno, self.parametros, self.entorno.recompensas
        metodo = f"Método: {self._config['metodo']} · γ {p['gamma'] / 100:.2f}"
        if self.modo == "limpiador":
            if self.fase == self.APRENDIENDO and self.entrenamiento.ultimo:
                return self._detalles_aprendizaje()
            metodo += (f" · {p['episodios']} ep. · α {p['alfa'] / 100:.2f}"
                       f" · ε {p['epsilon'] / 100:.2f}→{p['epsilon_min'] / 100:.2f}")
            return [metodo,
                    f"Orden al azar (azar {entorno.holgura}): {entorno.avance}/"
                    f"{len(entorno.objetivos)} objetivos · +{r['objetivo']} c/u, ±1 guía",
                    f"Batería: {entorno.bateria}/{entorno.capacidad_bateria} · "
                    "recarga en inicio y fin",
                    f"Premios: paso {r['paso']}, choque {r['obstaculo']}, "
                    f"batería {r['bateria']}, meta +{r['salida']}",
                    *self._detalles_tabla_q()]
        regla = "obligatorio" if entorno.tesoro_obligatorio else "opcional"
        ruta = entorno.ruta_enemigo
        enemigo = (describir_ruta(ruta) if ruta
                   else "sin patrulla" if entorno.usa_enemigo else "no")
        return [metodo,
                f"Tesoros {len(entorno.tesoros_recogidos)}/{len(entorno.tesoros)} ({regla}) "
                f"· tesoro {r['tesoro']:+d}, meta {r['salida']}",
                f"Enemigo: {enemigo}",
                f"Premios: paso {r['paso']}, choque {r['obstaculo']}, lodo {r['lodo']}"
                + (f", enemigo {r['enemigo']}" if ruta else "")]

    def _detalles_tabla_q(self):
        # tamaño y uso de la tabla; al ejecutar, los q del estado actual (ε = 0, sin aprender)
        agente = self.agente_q
        if agente is None:
            return ["Tabla Q: se crea nueva, toda en cero, al entrenar este entorno"]
        lineas = [f"Tabla Q: {agente.estados_visitados:,} de {agente.total_estados:,} "
                  f"estados con valor · {len(self.entrenamiento.retornos)}/"
                  f"{self.entrenamiento.episodios} ep."]
        if self.fase in (self.EJECUTANDO, self.FINALIZADO) and not self.entorno.terminado:
            lineas.append("ε = 0, Q fija · Q(s,·): " + self._valores_q_texto(
                agente.valores(self.entorno.estado), decimales=1))
        return lineas

    @staticmethod
    def _valores_q_texto(valores, decimales=2):
        return "  ".join(f"{flecha} {valor:.{decimales}f}"
                         for flecha, valor in zip(FLECHAS, valores))

    def _detalles_aprendizaje(self):
        # cada pieza del paso de q-learning recién jugado, con sus números
        entrenamiento, u = self.entrenamiento, self.entrenamiento.ultimo
        agente, flecha = entrenamiento.agente, FLECHAS[u.accion]
        fila, columna = divmod(u.estado[1], self.entorno.columnas)
        def numero(valor):
            # los negativos van entre paréntesis dentro de la fórmula
            return f"{valor:.2f}" if valor >= 0 else f"({valor:.2f})"

        objetivo = (f"[{u.recompensa} − {numero(u.antes)}]" if u.terminal else
                    f"[{u.recompensa} + {agente.gamma:.2f}·{numero(u.futuro)} − "
                    f"{numero(u.antes)}]")
        return [
            f"Episodio {u.episodio + 1}/{entrenamiento.episodios} · paso {u.paso} · "
            f"ε = {u.epsilon:.3f}" + (" · EN PAUSA" if self.pausado else ""),
            f"s = (avance {u.estado[0]}, casilla {fila + 1},{columna + 1}, batería "
            f"{u.estado[2]}) → {flecha} "
            + ("al azar (probabilidad ε)" if u.aleatoria else "de mayor Q (greedy)"),
            "Q(s,·) antes: " + self._valores_q_texto(u.valores_q),
            f"r = {u.recompensa:+d} · " + ("s′ terminal: se omite el valor futuro"
                                          if u.terminal else
                                          f"max Q(s′,·) = {u.futuro:.2f}"),
            f"Q(s,{flecha}) ← {u.antes:.2f} + {agente.alfa:.2f}·{objetivo} = {u.despues:.2f}",
            f"Solo cambia esa entrada · {agente.estados_visitados:,}/"
            f"{agente.total_estados:,} estados con valor",
        ]

    def _etiqueta(self, nombre, etiqueta):
        # botones cuyo texto depende de la fase
        if nombre == "ruta":
            return "Terminar ruta" if self.trazando is not None else "Elegir ruta del enemigo"
        if nombre == "ver":
            if self.fase == self.APRENDIENDO:
                return "Continuar" if self.pausado else "Pausar"
            return "Ver aprendizaje paso a paso"
        if nombre == "entrenar" and self.fase == self.APRENDIENDO:
            return "Completar"
        return etiqueta

    def _dibujar_panel(self):
        ventana, fuentes = self.ventana, self.fuentes
        pygame.draw.rect(ventana, PANEL, (750, 20, 470, 780))
        pygame.draw.rect(ventana, (75, 75, 75), (750, 20, 470, 780), 1)
        escribir(ventana, fuentes, "cuerpo", "Agentes y parámetros", TEXTO, posicion=(770, 36))
        escribir(ventana, fuentes, "pequena",
                 f"Tablero actual: {self.entorno.filas} × {self.entorno.columnas}",
                 SECUNDARIO, posicion=(1052, 42))
        for indice, (modo, rectangulo) in enumerate(self.botones_modo.items()):
            self._boton(rectangulo, f"{indice + 1} · {MODOS[modo]['nombre']} "
                                    f"({MODOS[modo]['metodo']})",
                        seleccionado=modo == self.modo)

        for indice, (nombre, (menos, campo, mas)) in enumerate(self.controles.items()):
            columna = indice // self.FILAS_CONTROLES
            escribir(ventana, fuentes, "pequena", PARAMETROS[nombre][0], SECUNDARIO,
                     posicion=(770 + columna * 220, menos.y + 6))
            self._boton(menos, "−", fuente="cuerpo")
            self._boton(mas, "+", fuente="cuerpo")
            activo = nombre == self.campo_activo
            pygame.draw.rect(ventana, LIBRE, campo)
            pygame.draw.rect(ventana, RASTRO if activo else DESACTIVADO, campo, 2 if activo else 1)
            escribir(ventana, fuentes, "pequena", self.entradas[nombre], TEXTO,
                     centro=campo.center)

        for nombre, rectangulo in self.botones_opcion.items():
            self._boton(rectangulo, OPCIONES[nombre][1](self.opciones[nombre]),
                        self._habilitado(nombre))
        escribir(ventana, fuentes, "pequena", "Velocidad", SECUNDARIO, posicion=(770, 596))
        for factor, rectangulo in self.botones_velocidad.items():
            self._boton(rectangulo, f"×{factor:g}", seleccionado=factor == self.velocidad)
        for nombre, (rectangulo, etiqueta) in self.botones.items():
            if BOTONES_DE_MODO.get(nombre, self.modo) == self.modo:
                self._boton(rectangulo, self._etiqueta(nombre, etiqueta),
                            self._habilitado(nombre))

        titulo = ("Paso de Q-learning" if self.fase == self.APRENDIENDO
                  else "Parámetros activos")
        escribir(ventana, fuentes, "pequena", titulo, SECUNDARIO,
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
