"""Pantalla única para generar, entrenar y ejecutar el agente."""
import threading
import time
import textwrap
import pygame

from agente import entrenar, entrenar_tabla_q
from cargador import seleccionar_y_configurar
from laberinto import (Laberinto, MODOS, RECOMPENSAS_LABERINTO,
                       MINIMO_ATAJOS_ENEMIGO)

# Paleta monocromática: el contraste comunica los estados, no el color.
FONDO, LIBRE, PANEL = (9, 9, 9), (17, 17, 17), (13, 13, 13)
TEXTO, SECUNDARIO, DESACTIVADO = (238, 238, 238), (145, 145, 145), (65, 65, 65)
TRAZO, RASTRO, LODO = (218, 218, 218), (245, 111, 66), (29, 29, 29)
OBSTACULO = (78, 78, 78)
RECARGA, ENEMIGO = (80, 155, 210), (220, 76, 76)


def escribir(superficie, fuentes, tipo, mensaje, color, centro=None, posicion=None):
    imagen = fuentes[tipo].render(mensaje, True, color)
    superficie.blit(imagen, imagen.get_rect(center=centro) if centro else posicion)


class PantallaJuego:
    INICIAL, ENTRENANDO, LISTO, EJECUTANDO, FINALIZADO = range(5)
    VELOCIDADES = (0.5, 1, 2, 5, 10)
    FILAS_CONTROLES = 11
    METODOS = {"plan": "Plan + Q", "tabla_q": "Tabla Q"}
    PASOS_PARAMETRO = {"episodios": 100}
    INTERVALO_BASE = .35

    def __init__(self, ventana, fuentes):
        self.ventana, self.fuentes = ventana, fuentes
        self.laberinto = Laberinto()
        self.modo = "ruta"
        # Mapa cargado desde archivo: permite reconstruirlo al cambiar de modo.
        self.cargado = None
        self.recompensas_mapa = {}
        self.agente = None
        self.fase = self.INICIAL
        self.progreso = 0
        self.version_entrenamiento = 0
        self.lado, self.origen_x, self.origen_y = 54, 43, 43
        self.mensaje = "Configura los valores y genera un laberinto."
        self.rastro, self.avisos = [self.laberinto.posicion], []
        self.movimientos, self.ultimo_movimiento = 0, time.monotonic()
        self.velocidad = 1
        self.parametros = {
            "filas": self.laberinto.filas,
            "columnas": self.laberinto.columnas,
            "atajos": 10,
            "lodo": len(self.laberinto.lodo),
            "tesoros": len(self.laberinto.tesoros),
            "inicio_fila": self.laberinto.inicio[0] + 1,
            "inicio_columna": self.laberinto.inicio[1] + 1,
            "fin_fila": self.laberinto.salida[0] + 1,
            "fin_columna": self.laberinto.salida[1] + 1,
            "pen_paso": 1,
            "pen_obstaculo": 10,
            "pen_lodo": 2,
            "pen_bateria": 40,
            "pen_enemigo": 100,
            "mov_enemigo": 6,
            # 0 = posición inicial del enemigo al azar.
            "enemigo_fila": 0,
            "enemigo_columna": 0,
            # Hiperparámetros de aprendizaje (α, γ, ε en %, para campos enteros).
            "alfa": 10,
            "gamma": 95,
            "epsilon": 100,
            "epsilon_min": 5,
            "episodios": 2500,
        }
        self.metodo = "plan"
        self.entradas = {nombre: str(valor)
                         for nombre, valor in self.parametros.items()}
        self.campo_activo = None
        self.reemplazar_entrada = False
        self.botones = {
            "generar": (pygame.Rect(770, 500, 140, 36), "Generar"),
            "cargar": (pygame.Rect(920, 500, 140, 36), "Cargar archivo"),
            "entrenar": (pygame.Rect(1070, 500, 140, 36), "Entrenar"),
            "ejecutar": (pygame.Rect(770, 546, 140, 36), "Ejecutar"),
            "reiniciar": (pygame.Rect(920, 546, 140, 36), "Reiniciar"),
            "metodo": (pygame.Rect(1070, 546, 140, 36), "Método"),
        }
        self.botones_modo = {}
        for indice, (modo, etiqueta) in enumerate(zip(
                MODOS, ("1 · Limpieza", "2 · Batería", "3 · Enemigo",
                        "4 · Laberinto"))):
            self.botones_modo[modo] = (
                pygame.Rect(770 + indice * 110, 72, 104, 34), etiqueta)
        # Velocidad de la simulación: multiplica el ritmo base de 0.35 s/paso.
        self.botones_velocidad = {
            factor: pygame.Rect(850 + indice * 48, 592, 44, 24)
            for indice, factor in enumerate(self.VELOCIDADES)}
        self.controles = {}
        for indice, nombre in enumerate(self.parametros):
            columna, fila = divmod(indice, self.FILAS_CONTROLES)
            x = 877 + columna * 220
            y = 120 + fila * 34
            self.controles[nombre] = (
                pygame.Rect(x, y, 25, 28),
                pygame.Rect(x + 28, y, 35, 28),
                pygame.Rect(x + 66, y, 25, 28))
        self._actualizar_geometria()

    def _habilitado(self, nombre):
        fases_permitidas = {
            "generar": (self.INICIAL, self.ENTRENANDO, self.LISTO,
                        self.EJECUTANDO, self.FINALIZADO),
            "cargar": (self.INICIAL, self.ENTRENANDO, self.LISTO,
                        self.EJECUTANDO, self.FINALIZADO),
            "entrenar": (self.INICIAL, self.FINALIZADO),
            "ejecutar": (self.LISTO,),
            "reiniciar": (self.FINALIZADO,),
            "metodo": (self.INICIAL, self.LISTO, self.FINALIZADO),
        }
        return self.fase in fases_permitidas[nombre]

    def procesar_evento(self, evento):
        if evento.type == pygame.KEYDOWN and self.campo_activo:
            self._procesar_tecla(evento)
            return
        if evento.type != pygame.MOUSEBUTTONDOWN or evento.button != 1:
            return

        acciones = {
            "generar": self._generar,
            "cargar": self._cargar,
            "entrenar": self._iniciar_entrenamiento,
            "ejecutar": self._ejecutar,
            "reiniciar": self._reiniciar,
            "metodo": self._cambiar_metodo,
        }
        for nombre, (rectangulo, _) in self.botones.items():
            if rectangulo.collidepoint(evento.pos) and self._habilitado(nombre):
                self._confirmar_campo()
                acciones[nombre]()
                return
        for factor, rectangulo in self.botones_velocidad.items():
            if rectangulo.collidepoint(evento.pos):
                self.velocidad = factor
                return
        for modo, (rectangulo, _) in self.botones_modo.items():
            if rectangulo.collidepoint(evento.pos):
                self._confirmar_campo()
                anterior, self.modo = self.modo, modo
                if self.cargado:
                    if not self._reconstruir_cargado():
                        self.modo = anterior
                else:
                    self._normalizar_parametros_dimensiones()
                    self.mensaje = "Modo modificado; pulsa Generar."
                return
        for nombre, (menos, campo, mas) in self.controles.items():
            if campo.collidepoint(evento.pos):
                self._confirmar_campo()
                self.campo_activo = nombre
                self.reemplazar_entrada = True
                return
            if menos.collidepoint(evento.pos):
                self._confirmar_campo()
                self._ajustar_parametro(nombre, -1)
                return
            if mas.collidepoint(evento.pos):
                self._confirmar_campo()
                self._ajustar_parametro(nombre, 1)
                return
        self._confirmar_campo()

    def _procesar_tecla(self, evento):
        nombre = self.campo_activo
        if evento.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._confirmar_campo()
            return
        if evento.key == pygame.K_ESCAPE:
            self.entradas[nombre] = str(self.parametros[nombre])
            self.campo_activo = None
            return
        if evento.key == pygame.K_BACKSPACE:
            if self.reemplazar_entrada:
                self.entradas[nombre] = ""
                self.reemplazar_entrada = False
            else:
                self.entradas[nombre] = self.entradas[nombre][:-1]
            return
        if (evento.unicode.isdigit()
                and (self.reemplazar_entrada or len(self.entradas[nombre]) < 3)):
            if self.reemplazar_entrada:
                self.entradas[nombre] = evento.unicode
                self.reemplazar_entrada = False
            else:
                self.entradas[nombre] += evento.unicode

    def _confirmar_campo(self):
        if self.campo_activo is None:
            return
        nombre = self.campo_activo
        try:
            valor = int(self.entradas[nombre])
        except ValueError:
            valor = self.parametros[nombre]
        minimo, maximo = self._limites_parametro(nombre)
        self.parametros[nombre] = max(minimo, min(maximo, valor))
        self.entradas[nombre] = str(self.parametros[nombre])
        self.campo_activo = None
        self.reemplazar_entrada = False
        if nombre in ("filas", "columnas"):
            self._normalizar_parametros_dimensiones()
        elif nombre.startswith("inicio_") or nombre.startswith("fin_"):
            self._limitar_obstaculos()
        self._parametro_modificado(nombre)

    def _configuracion_agente(self):
        penalizaciones = {
            "paso": -self.parametros["pen_paso"],
            "obstaculo": -self.parametros["pen_obstaculo"],
            "lodo": -self.parametros["pen_lodo"],
            "bateria": -self.parametros["pen_bateria"],
            "enemigo": -self.parametros["pen_enemigo"],
        }
        # Un mapa cargado impone sus premios en todos los modos; el modo
        # laberinto usa además los premios propios de "tesoro → meta".
        if self.recompensas_mapa:
            for clave in ("tesoro", "salida"):
                penalizaciones[clave] = self.recompensas_mapa[clave]
        elif self.modo == "laberinto":
            penalizaciones.update(RECOMPENSAS_LABERINTO)
        return {
            "modo": self.modo,
            "penalizaciones": penalizaciones,
            "pasos_enemigo": self.parametros["mov_enemigo"],
            "inicio_enemigo": self._inicio_enemigo(),
        }

    def _inicio_enemigo(self):
        fila = self.parametros["enemigo_fila"]
        columna = self.parametros["enemigo_columna"]
        return (fila - 1, columna - 1) if fila and columna else None

    def _actualizar_enemigo(self):
        """Rehace solo la patrulla en el laberinto actual (sin regenerarlo)."""
        if self.cargado:
            self._reconstruir_cargado()
            return
        if not self.laberinto.usa_enemigo:
            self.mensaje = "Parámetros del enemigo guardados (modo Enemigo)."
            return
        anterior = (self.laberinto.pasos_enemigo, self.laberinto.inicio_enemigo,
                    self.laberinto.ruta_enemigo)
        self.laberinto.pasos_enemigo = self.parametros["mov_enemigo"]
        self.laberinto.inicio_enemigo = self._inicio_enemigo()
        try:
            self.laberinto.ruta_enemigo = self.laberinto._crear_ruta_enemigo()
        except ValueError as error:
            (self.laberinto.pasos_enemigo, self.laberinto.inicio_enemigo,
             self.laberinto.ruta_enemigo) = anterior
            self.mensaje = str(error)
            return
        self.version_entrenamiento += 1
        self._aceptar_nuevo_laberinto("Patrulla del enemigo actualizada.")

    def _generar(self):
        self._confirmar_campo()
        self.cargado, self.recompensas_mapa = None, {}
        self.version_entrenamiento += 1
        inicio = (self.parametros["inicio_fila"] - 1,
                  self.parametros["inicio_columna"] - 1)
        salida = (self.parametros["fin_fila"] - 1,
                  self.parametros["fin_columna"] - 1)
        try:
            self.laberinto = Laberinto(
                self.laberinto.tesoro_obligatorio,
                filas=self.parametros["filas"],
                columnas=self.parametros["columnas"],
                inicio=inicio, salida=salida,
                aperturas=self.parametros["atajos"],
                cantidad_lodo=self.parametros["lodo"],
                cantidad_tesoros=self.parametros["tesoros"],
                **self._configuracion_agente())
        except ValueError as error:
            self.mensaje = str(error)
            return
        self._aceptar_nuevo_laberinto("Laberinto generado.")

    def _cargar(self):
        try:
            resultado = seleccionar_y_configurar()
            if resultado is None:
                return
            ruta, cuadricula, mapeo, paredes, recompensas = resultado
        except (OSError, UnicodeError, ValueError, RuntimeError) as error:
            self.mensaje = f"No se pudo cargar: {error}"
            return
        anterior = (self.modo, self.cargado, self.recompensas_mapa,
                    dict(self.parametros))
        if recompensas:
            # El mapa trae sus reglas: se abre en modo laberinto (tesoro →
            # meta) con sus recompensas; los demás modos siguen disponibles.
            self.modo, self.recompensas_mapa = "laberinto", recompensas
            for clave, nombre in (("paso", "pen_paso"), ("lodo", "pen_lodo"),
                                  ("obstaculo", "pen_obstaculo")):
                minimo, maximo = self._limites_parametro(nombre)
                self.parametros[nombre] = max(
                    minimo, min(maximo, -recompensas[clave]))
        else:
            self.recompensas_mapa = {}
        self.cargado = (ruta.rsplit('/', 1)[-1], cuadricula, mapeo, paredes)
        if not self._reconstruir_cargado():
            (self.modo, self.cargado, self.recompensas_mapa,
             self.parametros) = anterior
            self.entradas = {n: str(v) for n, v in self.parametros.items()}

    def _reconstruir_cargado(self):
        """Vuelve a crear el mapa cargado con el modo y parámetros actuales."""
        nombre, cuadricula, mapeo, paredes = self.cargado
        try:
            laberinto = Laberinto.desde_cuadricula(
                cuadricula, mapeo, self.laberinto.tesoro_obligatorio, paredes,
                **self._configuracion_agente())
        except ValueError as error:
            self.mensaje = f"No se pudo usar {nombre} en este modo: {error}"
            return False
        self.version_entrenamiento += 1
        self.laberinto = laberinto
        self._sincronizar_parametros()
        etiqueta = self.botones_modo[self.modo][1].split("· ")[-1]
        self._aceptar_nuevo_laberinto(f"{nombre} · modo {etiqueta}")
        return True

    def _aceptar_nuevo_laberinto(self, mensaje):
        self.agente, self.fase, self.progreso = None, self.INICIAL, 0
        self.mensaje = mensaje
        self._actualizar_geometria()
        self._colocar_en_inicio()

    def _sincronizar_parametros(self):
        self.parametros.update({
            "filas": self.laberinto.filas,
            "columnas": self.laberinto.columnas,
            "lodo": len(self.laberinto.lodo),
            "tesoros": len(self.laberinto.tesoros),
            "inicio_fila": self.laberinto.inicio[0] + 1,
            "inicio_columna": self.laberinto.inicio[1] + 1,
            "fin_fila": self.laberinto.salida[0] + 1,
            "fin_columna": self.laberinto.salida[1] + 1,
        })
        self.parametros["enemigo_fila"] = min(
            self.parametros["enemigo_fila"], self.laberinto.filas)
        self.parametros["enemigo_columna"] = min(
            self.parametros["enemigo_columna"], self.laberinto.columnas)
        self.entradas = {nombre: str(valor)
                         for nombre, valor in self.parametros.items()}
        self.campo_activo = None

    def _ajustar_parametro(self, nombre, cambio):
        cambio *= self.PASOS_PARAMETRO.get(nombre, 1)
        minimo, maximo = self._limites_parametro(nombre)
        self.parametros[nombre] = max(
            minimo, min(maximo, self.parametros[nombre] + cambio))
        self.entradas[nombre] = str(self.parametros[nombre])
        if nombre in ("filas", "columnas"):
            self._normalizar_parametros_dimensiones()
        elif nombre.startswith("inicio_") or nombre.startswith("fin_"):
            self._limitar_obstaculos()
        self._parametro_modificado(nombre)

    def _parametro_modificado(self, nombre):
        # Penalizaciones y enemigo se aplican al mapa cargado sin perderlo.
        if nombre in ("alfa", "gamma", "epsilon", "epsilon_min", "episodios"):
            self.mensaje = "Hiperparámetros actualizados; pulsa Entrenar."
        elif nombre == "mov_enemigo" or nombre.startswith("enemigo_"):
            self._actualizar_enemigo()
        elif self.cargado and nombre.startswith("pen_"):
            self._reconstruir_cargado()
        else:
            self.mensaje = "Parámetros modificados; pulsa Generar."

    def _limites_parametro(self, nombre):
        filas = self.parametros["filas"]
        columnas = self.parametros["columnas"]
        total = filas * columnas
        inicio = (self.parametros["inicio_fila"],
                  self.parametros["inicio_columna"])
        fin = (self.parametros["fin_fila"], self.parametros["fin_columna"])
        reservadas = {inicio, fin}
        disponibles = total - len(reservadas)
        limites = {
            "filas": (2, 20), "columnas": (2, 20),
            # Sin ciclos el enemigo bloquea pasillos sin alternativa.
            "atajos": (MINIMO_ATAJOS_ENEMIGO if self.modo == "enemigo" else 0, 100),
            "lodo": (0, disponibles - self.parametros["tesoros"]),
            "tesoros": (0, min(8, disponibles - self.parametros["lodo"])),
            "inicio_fila": (1, filas), "inicio_columna": (1, columnas),
            "fin_fila": (1, filas), "fin_columna": (1, columnas),
            "pen_paso": (1, 99), "pen_obstaculo": (1, 999),
            "pen_lodo": (1, 99), "pen_bateria": (1, 999),
            "pen_enemigo": (1, 999), "mov_enemigo": (1, 40),
            "enemigo_fila": (0, filas), "enemigo_columna": (0, columnas),
            "alfa": (1, 100), "gamma": (0, 100), "epsilon": (0, 100),
            "epsilon_min": (0, 100), "episodios": (100, 50000),
        }
        minimo, maximo = limites[nombre]
        return minimo, max(minimo, maximo)

    def _limitar_obstaculos(self):
        """Ajusta lodo y tesoros a las casillas disponibles."""
        for nombre in ("tesoros", "lodo"):
            _, maximo = self._limites_parametro(nombre)
            self.parametros[nombre] = min(self.parametros[nombre], maximo)
            self.entradas[nombre] = str(self.parametros[nombre])

    def _normalizar_parametros_dimensiones(self):
        """Mantiene válidos los demás campos al cambiar filas o columnas."""
        filas = self.parametros["filas"]
        columnas = self.parametros["columnas"]
        self.parametros["enemigo_fila"] = min(
            self.parametros["enemigo_fila"], filas)
        self.parametros["enemigo_columna"] = min(
            self.parametros["enemigo_columna"], columnas)
        self.parametros["inicio_fila"] = min(
            self.parametros["inicio_fila"], filas)
        self.parametros["fin_fila"] = min(self.parametros["fin_fila"], filas)
        self.parametros["inicio_columna"] = min(
            self.parametros["inicio_columna"], columnas)
        self.parametros["fin_columna"] = min(
            self.parametros["fin_columna"], columnas)

        inicio = (self.parametros["inicio_fila"],
                  self.parametros["inicio_columna"])
        fin = (self.parametros["fin_fila"], self.parametros["fin_columna"])
        if inicio == fin:
            nueva_salida = ((filas, columnas)
                            if inicio != (filas, columnas) else (1, 1))
            (self.parametros["fin_fila"],
             self.parametros["fin_columna"]) = nueva_salida

        inicio = (self.parametros["inicio_fila"],
                  self.parametros["inicio_columna"])
        fin = (self.parametros["fin_fila"], self.parametros["fin_columna"])
        reservadas = {inicio, fin}
        total_util = filas * columnas - len(reservadas)
        self.parametros["tesoros"] = min(
            self.parametros["tesoros"], 8, total_util)
        self.parametros["lodo"] = min(
            self.parametros["lodo"], total_util - self.parametros["tesoros"])
        self._limitar_obstaculos()
        minimo, _ = self._limites_parametro("atajos")
        self.parametros["atajos"] = max(self.parametros["atajos"], minimo)
        for nombre in self.parametros:
            self.entradas[nombre] = str(self.parametros[nombre])

    def _actualizar_geometria(self):
        disponible = 700
        self.lado = max(20, min(54, disponible // max(
            self.laberinto.filas, self.laberinto.columnas)))
        ancho = self.laberinto.columnas * self.lado
        alto = self.laberinto.filas * self.lado
        self.origen_x = 30 + (disponible - ancho) // 2
        self.origen_y = 60 + (disponible - alto) // 2

    def _iniciar_entrenamiento(self):
        self.version_entrenamiento += 1
        version = self.version_entrenamiento
        self.fase, self.progreso, self.agente = self.ENTRENANDO, 0, None
        self._colocar_en_inicio()
        copia = self.laberinto.clonar()
        threading.Thread(target=self._trabajo_entrenamiento,
                         args=(copia, version), daemon=True).start()

    def _trabajo_entrenamiento(self, copia, version):
        # La copia evita mover el agente visible durante el entrenamiento.
        def informar_progreso(valor):
            if version == self.version_entrenamiento:
                self.progreso = valor

        if self.metodo == "tabla_q":
            agente = entrenar_tabla_q(copia, informar_progreso=informar_progreso,
                                      **self._hiperparametros())
            if version == self.version_entrenamiento:
                self.progreso = 100
                self.agente, self.fase = agente, self.LISTO
                resultado, pasos, puntos = agente.evaluacion
                textos = {"salida": f"llega a la meta en {pasos} pasos ({puntos} pts)",
                          "bateria": f"se queda sin batería tras {pasos} pasos",
                          "enemigo": f"el enemigo lo atrapa tras {pasos} pasos",
                          None: f"no termina en {pasos} pasos"}
                tabla = agente.tabla_q
                self.mensaje = (
                    f"Tabla Q: {len(tabla.visitados)} estados visitados, "
                    f"{agente.episodios_exitosos}/{self.parametros['episodios']} "
                    f"episodios exitosos. Política greedy: {textos[resultado]}.")
            return
        agente = entrenar(copia, informar_progreso=informar_progreso,
                          **self._hiperparametros())
        if version == self.version_entrenamiento:
            self.progreso = 100
            if agente.ruta_planeada:
                if agente.ruta_enemigo:
                    self.laberinto.ruta_enemigo = list(agente.ruta_enemigo)
                    self.laberinto.reiniciar()
                self.agente, self.fase = agente, self.LISTO
                meta = ("tesoro y meta" if self.laberinto.objetivo == "tesoro"
                        else "limpieza completa")
                self.mensaje = (f"Entrenado: {meta} en "
                                f"{len(agente.ruta_planeada) - 1} pasos.")
            else:
                self.agente, self.fase = None, self.INICIAL
                self.mensaje = "No existe una ruta segura con estos parámetros."

    def _cambiar_metodo(self):
        self.metodo = "tabla_q" if self.metodo == "plan" else "plan"
        # Una tabla Q nueva para cada entrenamiento: se descarta la anterior.
        self.agente, self.fase = None, self.INICIAL
        self._colocar_en_inicio()
        self.mensaje = f"Método de entrenamiento: {self.METODOS[self.metodo]}."

    def _hiperparametros(self):
        return {
            "episodios": self.parametros["episodios"],
            "alfa": self.parametros["alfa"] / 100,
            "gamma": self.parametros["gamma"] / 100,
            "epsilon": self.parametros["epsilon"] / 100,
            "epsilon_minimo": min(self.parametros["epsilon_min"],
                                  self.parametros["epsilon"]) / 100,
        }

    def _ejecutar(self):
        self._colocar_en_inicio()
        self.agente.reiniciar_ejecucion()
        self.fase = self.EJECUTANDO

    def _reiniciar(self):
        self._colocar_en_inicio()
        self.fase = self.LISTO

    def _colocar_en_inicio(self):
        self.estado = self.laberinto.reiniciar()
        self.rastro, self.avisos = [self.laberinto.posicion], []
        self.movimientos, self.ultimo_movimiento = 0, time.monotonic()

    def actualizar(self):
        if (self.fase != self.EJECUTANDO
                or time.monotonic() - self.ultimo_movimiento
                < self.INTERVALO_BASE / self.velocidad):
            return
        self.ultimo_movimiento = time.monotonic()
        puntuacion_anterior = self.laberinto.puntuacion
        estado = (self.laberinto.estado_q if self.agente.metodo == "tabla_q"
                  else self.estado)
        accion = self.agente.elegir_para_ejecucion(
            estado, self.laberinto.acciones_validas())
        self.estado, _, terminado = self.laberinto.mover(accion)
        self.movimientos += 1
        self.rastro.append(self.laberinto.posicion)
        fila, columna = self.laberinto.posicion
        cambio = self.laberinto.puntuacion - puntuacion_anterior
        self.avisos.append([
            f"{cambio:+d}", self.origen_x + columna*self.lado + self.lado//2,
            self.origen_y + fila*self.lado, 255,
            SECUNDARIO if cambio < 0 else TEXTO,
        ])
        limite = max(500, len(self.laberinto.casillas_limpiables) * 10)
        if terminado or self.movimientos >= limite:
            self.fase = self.FINALIZADO
            resultados = {
                "salida": "Salida alcanzada",
                "bateria": "Batería agotada",
                "enemigo": "El enemigo atrapó al agente",
                None: "Límite de movimientos alcanzado",
            }
            self.mensaje = (f"{resultados.get(self.laberinto.resultado)} · "
                            f"{self.movimientos} pasos · "
                            f"{self.laberinto.puntuacion} puntos")

    def dibujar(self):
        self.ventana.fill(FONDO)
        self._dibujar_laberinto()
        self._dibujar_panel()
        self._dibujar_avisos()

    def _dibujar_laberinto(self):
        lado = self.lado
        centro = lado // 2
        for fila in range(self.laberinto.filas):
            for columna in range(self.laberinto.columnas):
                posicion = fila, columna
                x, y = self.origen_x + columna*lado, self.origen_y + fila*lado
                if posicion in self.laberinto.obstaculos:
                    color = OBSTACULO
                else:
                    color = LODO if posicion in self.laberinto.lodo else LIBRE
                pygame.draw.rect(self.ventana, color, (x+1, y+1, lado-2, lado-2))
                pygame.draw.rect(self.ventana, (35, 35, 35), (x, y, lado, lado), 1)
                if self.laberinto.usa_bateria and posicion in self.laberinto.recargas:
                    margen_recarga = max(3, lado // 8)
                    pygame.draw.rect(
                        self.ventana, RECARGA,
                        (x + margen_recarga, y + margen_recarga,
                         lado - 2 * margen_recarga, lado - 2 * margen_recarga), 2)
                    pygame.draw.line(self.ventana, RECARGA,
                                     (x + centro, y + margen_recarga + 3),
                                     (x + centro, y + lado - margen_recarga - 3), 2)
                    pygame.draw.line(self.ventana, RECARGA,
                                     (x + margen_recarga + 3, y + centro),
                                     (x + lado - margen_recarga - 3, y + centro), 2)
                if posicion in self.rastro[:-1]:
                    marca = max(3, lado // 9)
                    pygame.draw.rect(self.ventana, RASTRO,
                                     (x+centro-marca//2, y+centro-marca//2,
                                      marca, marca))
                if posicion == self.laberinto.salida:
                    margen = max(4, lado // 5)
                    pygame.draw.rect(self.ventana, TRAZO,
                                     (x+margen, y+margen, lado-2*margen,
                                      lado-2*margen), 2)
                elif (posicion in self.laberinto.tesoros
                      and posicion not in self.laberinto.tesoros_recogidos):
                    radio = max(5, lado // 3)
                    rombo = ((x+centro, y+centro-radio),
                             (x+centro+radio, y+centro),
                             (x+centro, y+centro+radio),
                             (x+centro-radio, y+centro))
                    pygame.draw.polygon(self.ventana, TRAZO, rombo, 2)
                    pygame.draw.circle(self.ventana, TRAZO,
                                       (x+centro, y+centro), max(2, lado//18))
                elif posicion in self.laberinto.lodo:
                    for desplazamiento in range(max(5, lado//5), lado-4,
                                                max(6, lado//4)):
                        pygame.draw.line(self.ventana, SECUNDARIO,
                                         (x+desplazamiento, y+lado-5),
                                         (x+min(lado-4, desplazamiento+lado//5),
                                          y+5), 1)
                elif posicion in self.laberinto.obstaculos:
                    margen = max(4, lado // 5)
                    pygame.draw.line(self.ventana, TRAZO,
                                     (x+margen, y+margen),
                                     (x+lado-margen, y+lado-margen), 2)
                    pygame.draw.line(self.ventana, TRAZO,
                                     (x+lado-margen, y+margen),
                                     (x+margen, y+lado-margen), 2)

        for (f1, c1), (f2, c2) in self.laberinto.paredes:
            if f1 == f2:
                x, y = self.origen_x + max(c1, c2)*lado, self.origen_y + f1*lado
                pygame.draw.line(self.ventana, TRAZO, (x, y), (x, y+lado), 3)
            else:
                x, y = self.origen_x + c1*lado, self.origen_y + max(f1, f2)*lado
                pygame.draw.line(self.ventana, TRAZO, (x, y), (x+lado, y), 3)
        pygame.draw.rect(self.ventana, TRAZO,
                         (self.origen_x, self.origen_y,
                          self.laberinto.columnas*lado,
                          self.laberinto.filas*lado), 3)

        fila, columna = self.laberinto.posicion
        centro_x = self.origen_x + columna*lado + centro
        centro_y = self.origen_y + fila*lado + centro
        radio_agente = max(6, min(18, lado//3))
        pygame.draw.circle(self.ventana, FONDO, (centro_x, centro_y), radio_agente)
        pygame.draw.circle(self.ventana, TEXTO, (centro_x, centro_y), radio_agente, 2)
        punta = max(4, radio_agente // 2)
        pygame.draw.polygon(self.ventana, TEXTO,
                            ((centro_x-punta//2, centro_y-punta),
                             (centro_x+punta, centro_y),
                             (centro_x-punta//2, centro_y+punta)))

        if self.laberinto.posicion_enemigo is not None:
            fila_e, columna_e = self.laberinto.posicion_enemigo
            ex = self.origen_x + columna_e*lado + centro
            ey = self.origen_y + fila_e*lado + centro
            radio = max(6, min(17, lado//3))
            pygame.draw.circle(self.ventana, ENEMIGO, (ex, ey), radio, 2)
            pygame.draw.line(self.ventana, ENEMIGO,
                             (ex-radio//2, ey-radio//2),
                             (ex+radio//2, ey+radio//2), 2)
            pygame.draw.line(self.ventana, ENEMIGO,
                             (ex+radio//2, ey-radio//2),
                             (ex-radio//2, ey+radio//2), 2)

    def _descripcion_enemigo(self):
        ruta = self.laberinto.ruta_enemigo
        if not ruta:
            return "sin patrulla"
        pasos = len(ruta) // 2
        origen = f"({ruta[0][0] + 1}, {ruta[0][1] + 1})"
        aviso = ("" if pasos == self.laberinto.pasos_enemigo
                 else f" (no caben {self.laberinto.pasos_enemigo})")
        return f"desde {origen}, {pasos} pasos ida y vuelta{aviso}"

    def _dibujar_panel(self):
        pygame.draw.rect(self.ventana, PANEL, (750, 20, 470, 780))
        pygame.draw.rect(self.ventana, (75, 75, 75), (750, 20, 470, 780), 1)
        escribir(self.ventana, self.fuentes, "cuerpo", "Agentes y parámetros", TEXTO,
                 posicion=(770, 36))
        escribir(self.ventana, self.fuentes, "pequena",
                 f"Tablero actual: {self.laberinto.filas} × {self.laberinto.columnas}",
                 SECUNDARIO, posicion=(1052, 42))

        raton = pygame.mouse.get_pos()
        for modo, (rectangulo, etiqueta) in self.botones_modo.items():
            seleccionado = modo == self.modo
            sobre = rectangulo.collidepoint(raton)
            pygame.draw.rect(self.ventana,
                             TEXTO if sobre else (DESACTIVADO if seleccionado else PANEL),
                             rectangulo)
            pygame.draw.rect(self.ventana, TEXTO, rectangulo, 1)
            escribir(self.ventana, self.fuentes, "pequena", etiqueta,
                     FONDO if sobre else TEXTO, centro=rectangulo.center)

        etiquetas = {
            "filas": "Filas", "columnas": "Columnas",
            "atajos": "Atajos %", "lodo": "Lodo", "tesoros": "Tesoros",
            "inicio_fila": "Inicio fila", "inicio_columna": "Inicio col.",
            "fin_fila": "Fin fila", "fin_columna": "Fin col.",
            "pen_paso": "Pen. paso", "pen_obstaculo": "Pen. choque",
            "pen_lodo": "Pen. lodo", "pen_bateria": "Pen. batería",
            "pen_enemigo": "Pen. enemigo", "mov_enemigo": "Longitud bucle",
            "enemigo_fila": "Enemigo fila", "enemigo_columna": "Enemigo col.",
            "alfa": "α (%)", "gamma": "γ (%)", "epsilon": "ε inicial (%)",
            "epsilon_min": "ε mínimo (%)", "episodios": "Episodios",
        }
        for indice, (nombre, (menos, campo, mas)) in enumerate(self.controles.items()):
            y = menos.y + 6
            columna = indice // self.FILAS_CONTROLES
            escribir(self.ventana, self.fuentes, "pequena", etiquetas[nombre],
                     SECUNDARIO, posicion=(770 + columna * 220, y))
            for rectangulo, signo in ((menos, "−"), (mas, "+")):
                sobre = rectangulo.collidepoint(raton)
                pygame.draw.rect(self.ventana, TEXTO if sobre else PANEL, rectangulo)
                pygame.draw.rect(self.ventana, TEXTO, rectangulo, 1)
                escribir(self.ventana, self.fuentes, "cuerpo", signo,
                         FONDO if sobre else TEXTO, centro=rectangulo.center)
            activo = nombre == self.campo_activo
            pygame.draw.rect(self.ventana, LIBRE, campo)
            pygame.draw.rect(self.ventana, RASTRO if activo else DESACTIVADO,
                             campo, 2 if activo else 1)
            escribir(self.ventana, self.fuentes, "pequena",
                     self.entradas[nombre], TEXTO, centro=campo.center)

        escribir(self.ventana, self.fuentes, "pequena", "Velocidad", SECUNDARIO,
                 posicion=(770, 596))
        for factor, rectangulo in self.botones_velocidad.items():
            seleccionado = factor == self.velocidad
            sobre = rectangulo.collidepoint(raton)
            pygame.draw.rect(self.ventana,
                             TEXTO if sobre else (DESACTIVADO if seleccionado else PANEL),
                             rectangulo)
            pygame.draw.rect(self.ventana, TEXTO, rectangulo, 1)
            escribir(self.ventana, self.fuentes, "pequena", f"×{factor:g}",
                     FONDO if sobre else TEXTO, centro=rectangulo.center)

        for nombre, (rectangulo, etiqueta) in self.botones.items():
            if nombre == "metodo":
                etiqueta = f"Método: {self.METODOS[self.metodo]}"
            habilitado = self._habilitado(nombre)
            sobre = habilitado and rectangulo.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(self.ventana, TEXTO if sobre else PANEL, rectangulo)
            pygame.draw.rect(self.ventana, TEXTO if habilitado else DESACTIVADO,
                             rectangulo, 1)
            escribir(self.ventana, self.fuentes, "pequena", etiqueta,
                     FONDO if sobre else (TEXTO if habilitado else DESACTIVADO),
                     centro=rectangulo.center)

        modo_texto = {"ruta": "Limpieza completa", "bateria": "Batería",
                      "enemigo": "Batería + enemigo",
                      "laberinto": "Laberinto (tesoro → meta)"}[self.laberinto.modo]
        detalles = [
            f"Modo activo: {modo_texto}",
            (f"Entrenamiento: {self.METODOS[self.metodo]} · "
             f"{self.parametros['episodios']} ep. · "
             f"α {self.parametros['alfa'] / 100:.2f} · γ {self.parametros['gamma'] / 100:.2f}"
             f" · ε {self.parametros['epsilon'] / 100:.2f}→"
             f"{self.parametros['epsilon_min'] / 100:.2f}"),
        ]
        if self.laberinto.objetivo == "tesoro":
            detalles.append(
                f"Objetivo: tesoro ({len(self.laberinto.tesoros_recogidos)}/"
                f"{len(self.laberinto.tesoros)}) y luego meta · "
                f"tesoro {self.laberinto.penalizaciones['tesoro']:+d}, "
                f"meta {self.laberinto.penalizaciones['salida']}")
        else:
            detalles.append(
                f"Limpieza: "
                f"{len(self.laberinto.casillas_visitadas & set(self.laberinto.casillas_limpiables))}/"
                f"{len(self.laberinto.casillas_limpiables)} casillas"
                + (f" · {self.laberinto.fuera_de_alcance} fuera del alcance de la batería"
                   if self.laberinto.fuera_de_alcance else ""))
        if self.laberinto.usa_bateria:
            detalles.append(
                f"Batería: {self.laberinto.bateria}/{self.laberinto.capacidad_bateria} "
                "· recarga en inicio/fin")
        if self.laberinto.usa_enemigo:
            detalles.append(
                f"Enemigo: {self._descripcion_enemigo()}")
        penal = self.laberinto.penalizaciones
        extras = ""
        if self.laberinto.usa_bateria:
            extras += f", batería {penal['bateria']}"
        if self.laberinto.usa_enemigo:
            extras += f", enemigo {penal['enemigo']}"
        detalles.append(
            f"Recompensas: paso {penal['paso']}, choque {penal['obstaculo']}, "
            f"lodo {penal['lodo']}{extras}")
        escribir(self.ventana, self.fuentes, "pequena", "Parámetros activos", SECUNDARIO,
                 posicion=(770, 626))
        for indice, linea in enumerate(detalles):
            escribir(self.ventana, self.fuentes, "pequena", linea, TEXTO,
                     posicion=(770, 644 + indice*16))

        if self.fase == self.ENTRENANDO:
            pygame.draw.rect(self.ventana, DESACTIVADO, (770, 740, 420, 6))
            pygame.draw.rect(self.ventana, RASTRO,
                             (770, 740, int(420*self.progreso/100), 6))
        escribir(self.ventana, self.fuentes, "pequena", "Estado", SECUNDARIO,
                 posicion=(770, 750))
        for indice, linea in enumerate(textwrap.wrap(self.mensaje, width=62)[:2]):
            escribir(self.ventana, self.fuentes, "pequena", linea, TEXTO,
                     posicion=(770, 767 + indice*16))

    def _dibujar_muestra(self, tipo, x, y):
        """Dibuja los símbolos geométricos de la leyenda."""
        if tipo == "agente":
            pygame.draw.circle(self.ventana, TRAZO, (x, y), 6, 1)
            pygame.draw.polygon(self.ventana, TRAZO,
                                ((x-2, y-3), (x+4, y), (x-2, y+3)))
        elif tipo == "salida":
            pygame.draw.rect(self.ventana, TRAZO, (x-6, y-6, 12, 12), 1)
            pygame.draw.rect(self.ventana, TRAZO, (x-3, y-3, 6, 6), 1)
        elif tipo == "tesoro":
            pygame.draw.polygon(self.ventana, TRAZO,
                                ((x, y-7), (x+7, y), (x, y+7), (x-7, y)), 1)
        elif tipo == "lodo":
            for desplazamiento in (-5, 0, 5):
                pygame.draw.line(self.ventana, SECUNDARIO,
                                 (x+desplazamiento-2, y+5),
                                 (x+desplazamiento+2, y-5), 1)
        else:
            pygame.draw.line(self.ventana, TRAZO, (x-7, y), (x+7, y), 3)

    def _dibujar_avisos(self):
        activos = []
        for aviso in self.avisos:
            aviso[2], aviso[3] = aviso[2] - 1, aviso[3] - 6
            if aviso[3] > 0:
                imagen = self.fuentes["cuerpo"].render(aviso[0], True, aviso[4])
                imagen.set_alpha(aviso[3])
                self.ventana.blit(imagen, (aviso[1] - imagen.get_width()//2, aviso[2]))
                activos.append(aviso)
        self.avisos = activos
