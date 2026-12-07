# punto de entrada: python main.py
import pygame
from pantalla import PantallaJuego


def crear_fuentes():
    # primera fuente disponible de la lista, en tres tamaños
    familia = pygame.font.match_font("arial,helvetica,dejavusans")
    return {
        "titulo": pygame.font.Font(familia, 36),
        "cuerpo": pygame.font.Font(familia, 18),
        "pequena": pygame.font.Font(familia, 14),
        "icono": pygame.font.Font(familia, 20),
    }


def main():
    pygame.init()
    ventana = pygame.display.set_mode((1240, 820))
    pygame.display.set_caption("Maze Q-Learning")
    reloj = pygame.time.Clock()
    juego = PantallaJuego(ventana, crear_fuentes())

    # bucle principal: eventos, un paso de simulación y dibujo a 60 fps
    ejecutando = True
    while ejecutando:
        for evento in pygame.event.get():
            if evento.type == pygame.QUIT:
                ejecutando = False
            else:
                juego.procesar_evento(evento)
        juego.actualizar()
        juego.dibujar()
        pygame.display.flip()
        reloj.tick(60)

    pygame.quit()


if __name__ == "__main__":
    main()
