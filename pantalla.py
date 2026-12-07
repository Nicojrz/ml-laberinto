# pantalla única para generar, entrenar y ejecutar los agentes
from pathlib import Path
import textwrap
import threading
import time

import pygame

from agente import entrenar_bellman, entrenar_tabla_q
from cargador import seleccionar_y_configurar
from laberinto import Laberinto, MAXIMO_LADO, MAXIMO_TESOROS, MINIMO_ATAJOS_ENEMIGO
from limpiador import Limpiador, TAMANOS

# paleta monocromática: el contraste comunica los estados, no el color
FONDO, LIBRE, PANEL = (9, 9, 9), (17, 17, 17), (13, 13, 13)
TEXTO, SECUNDARIO, DESACTIVADO = (238, 238, 238), (145, 145, 145), (65, 65, 65)
TRAZO, RASTRO, LODO = (218, 218, 218), (245, 111, 66), (29, 29, 29)
OBSTACULO = (78, 78, 78)
RECARGA, ENEMIGO = (80, 155, 210), (220, 76, 76)

# cada modo fija su método, los campos que muestra y las opciones que se alternan
MODOS = {
    "laberinto": {
        "nombre": "Laberinto", "metodo": "Bellman", "entrenar": entrenar_bellman,
        "campos": ("filas", "columnas", "atajos", "lodo", "tesoros", "inicio_fila",
                   "inicio_columna", "fin_fila", "fin_columna", "pen_paso",
                   "pen_obstaculo", "pen_lodo", "pen_enemigo", "mov_enemigo", "gamma"),
        "opciones": ("enemigo", "tesoro_obligatorio"),
    },
    "limpiador": {
        "nombre": "Robot limpiador", "metodo": "Tabla Q", "entrenar": entrenar_tabla_q,
        "campos": ("pen_paso", "pen_obstaculo", "pen_bateria", "alfa", "gamma",
                   "epsilon", "epsilon_min", "episodios"),
        "opciones": ("tamano",),
    },
}
# opciones de un clic: valores que recorren y texto del botón
OPCIONES = {
    "enemigo": ((False, True), lambda v: f"Enemigo: {'sí' if v else 'no'}"),
    "tesoro_obligatorio": ((True, False),
                           lambda v: f"Tesoro: {'obligatorio' if v else 'opcional'}"),
    "tamano": (TAMANOS, lambda v: f"Tablero: {v} × {v}"),
}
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
}
HIPERPARAMETROS = ("alfa", "gamma", "epsilon", "epsilon_min", "episodios")
# campos que cambian las reglas sin cambiar el tablero
REGLAS = ("pen_paso", "pen_obstaculo", "pen_lodo", "pen_bateria", "pen_enemigo",
          "mov_enemigo")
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
    INICIAL, ENTRENANDO, LISTO, EJECUTANDO, FINALIZADO = range(5)
    VELOCIDADES = (0.5, 1, 2, 5, 10)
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
            # su texto depende de si se está trazando la ruta
            "ruta": (pygame.Rect(770, 456, 215, 30), ""),
        }
        self.botones_modo = {modo: pygame.Rect(770 + i * 225, 72, 215, 34)
                             for i, modo in enumerate(MODOS)}
        self.botones_velocidad = {factor: pygame.Rect(850 + i * 42, 592, 38, 24)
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
        if nombre == "ruta" and not (self.modo == "laberinto" and self.opciones["enemigo"]):
            return False
        fases = {
            "generar": range(5), "cargar": range(5),
            "entrenar": (self.INICIAL, self.FINALIZADO),
            "ejecutar": (self.LISTO,), "reiniciar": (self.FINALIZADO,),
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
        # reglas del laberinto comunes a un tablero generado, cargado o rehecho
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
            fabrica = lambda: Limpiador(self.opciones["tamano"], self._recompensas())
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
        # mismo tablero con las reglas actuales (la sala del limpiador siempre es igual)
        if self.modo == "limpiador":
            self._generar(mensaje)
        else:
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
        # cualquier cambio del entorno invalida el entrenamiento anterior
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

    def _iniciar_entrenamiento(self):
        if self.trazando is not None:
            self._terminar_ruta()
            if self.trazando is not None:
                return
        self._aceptar_nuevo_entorno("Entrenando…")
        self.fase = self.ENTRENANDO
        # se entrena sobre una copia para no mover el agente visible
        threading.Thread(target=self._trabajo_entrenamiento,
                         args=(self._config["entrenar"], self._hiperparametros(),
                               self.entorno.clonar(), self.version_entrenamiento),
                         daemon=True).start()

    def _trabajo_entrenamiento(self, entrenar, hiperparametros, copia, version):
        # hilo de fondo; si el entorno cambió mientras tanto, el resultado se descarta
        def informar_progreso(valor):
            if version == self.version_entrenamiento:
                self.progreso = valor

        try:
            agente = entrenar(copia, informar_progreso=informar_progreso, **hiperparametros)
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
            resumen = (f"Tabla Q: {agente.estados_visitados:,} estados visitados, "
                       f"{agente.episodios_exitosos}/{hiperparametros['episodios']} "
                       "episodios exitosos.")
        else:
            resumen = f"Bellman: {agente.total_estados:,} estados, {agente.barridos:,} barridos."
        self.agente, self.fase, self.progreso = agente, self.LISTO, 100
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
        # avanza un paso de la ejecución visual cuando toca según la velocidad
        if (self.fase != self.EJECUTANDO or time.monotonic() - self.ultimo_movimiento
                < self.INTERVALO_BASE / self.velocidad):
            return
        self.ultimo_movimiento = time.monotonic()
        entorno = self.entorno
        # visualización: ε = 0 y sin actualizar la tabla
        accion = self.agente.elegir_accion(self.estado, explorar=False)
        self.estado, recompensa, terminado = entorno.mover(accion)
        self.rastro.append(entorno.posicion)
        cx, cy = self._centro(entorno.posicion)
        # número flotante con la recompensa del paso
        self.avisos.append([f"{recompensa:+d}", cx, cy - self.lado // 2, 255,
                            SECUNDARIO if recompensa < 0 else TEXTO])
        if terminado or entorno.pasos >= entorno.limite_pasos:
            self.fase = self.FINALIZADO
            self.mensaje = (f"{RESULTADOS[entorno.resultado]} · {entorno.pasos} pasos · "
                            f"{entorno.puntuacion} puntos")

    # ---------- dibujo ----------

    def _actualizar_geometria(self):
        # tamaño de casilla para que el tablero quepa en 700 px, centrado
        disponible = 700
        entorno = self.entorno
        self.lado = max(20, min(64, disponible // max(entorno.filas, entorno.columnas)))
        self.origen_x = 30 + (disponible - entorno.columnas * self.lado) // 2
        self.origen_y = 60 + (disponible - entorno.filas * self.lado) // 2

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

    def dibujar(self):
        self.ventana.fill(FONDO)
        self._dibujar_tablero()
        self._dibujar_patrulla()
        self._dibujar_agentes()
        self._dibujar_panel()
        self._dibujar_avisos()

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
            metodo += (f" · {p['episodios']} ep. · α {p['alfa'] / 100:.2f}"
                       f" · ε {p['epsilon'] / 100:.2f}→{p['epsilon_min'] / 100:.2f}")
            return [metodo,
                    f"Limpias: {entorno.avance}/{len(entorno.objetivos)} "
                    f"(+{r['objetivo']} c/u, ±1 al acercarse) · meta +{r['salida']}",
                    f"Batería: {entorno.bateria}/{entorno.capacidad_bateria} · "
                    "recarga en inicio y fin",
                    f"Premios: paso {r['paso']}, choque {r['obstaculo']}, "
                    f"batería {r['bateria']}"]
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
            if nombre == "ruta":
                if self.modo != "laberinto":
                    continue
                etiqueta = ("Terminar ruta" if self.trazando is not None
                            else "Elegir ruta del enemigo")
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
