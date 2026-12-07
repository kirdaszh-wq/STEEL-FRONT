import pygame

PANEL = (24, 28, 24)
PANEL_LIGHT = (38, 44, 38)
PANEL_DARK = (16, 19, 16)
ACCENT = (176, 146, 66)
ACCENT_BRIGHT = (222, 190, 110)
TEXT = (222, 226, 214)
TEXT_DIM = (150, 156, 146)
RED = (196, 80, 74)
BLUE = (86, 140, 214)
GREEN = (110, 170, 90)
DANGER = (210, 92, 70)

_fonts = {}


def fonts():
    if not _fonts:
        try:
            _fonts['big'] = pygame.font.SysFont('arialblack', 52)
            _fonts['title'] = pygame.font.SysFont('arial', 34)
            _fonts['ui'] = pygame.font.SysFont('arial', 22)
            _fonts['small'] = pygame.font.SysFont('arial', 17)
            _fonts['tiny'] = pygame.font.SysFont('arial', 14)
        except Exception:
            _fonts['big'] = pygame.font.Font(None, 64)
            _fonts['title'] = pygame.font.Font(None, 44)
            _fonts['ui'] = pygame.font.Font(None, 28)
            _fonts['small'] = pygame.font.Font(None, 22)
            _fonts['tiny'] = pygame.font.Font(None, 18)
    return _fonts


class Button:
    def __init__(self, rect, label, action, enabled=True, hint=''):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.action = action
        self.enabled = enabled
        self.hint = hint
        self.hover = False

    def draw(self, surface, fonts_dict):
        color = PANEL_LIGHT if self.enabled else PANEL_DARK
        if self.enabled and self.hover:
            color = ACCENT
        border = ACCENT_BRIGHT if self.enabled and self.hover else ACCENT if self.enabled else (60, 62, 58)
        pygame.draw.rect(surface, color, self.rect, border_radius=4)
        pygame.draw.rect(surface, border, self.rect, 2, border_radius=4)
        text_color = (30, 28, 20) if self.enabled and self.hover else (TEXT if self.enabled else TEXT_DIM)
        label = fonts_dict['ui'].render(self.label, True, text_color)
        surface.blit(label, label.get_rect(center=self.rect.center))


def draw_panel(surface, rect, title=None, fonts_dict=None):
    pygame.draw.rect(surface, PANEL, rect, border_radius=8)
    pygame.draw.rect(surface, (70, 76, 66), rect, 2, border_radius=8)
    if title and fonts_dict:
        label = fonts_dict['title'].render(title, True, ACCENT_BRIGHT)
        surface.blit(label, (rect.x + 18, rect.y + 12))


def text(surface, value, size, color, pos, center=False, shadow=True):
    fonts_dict = fonts()
    font = fonts_dict[size]
    label = font.render(value, True, color)
    rect = label.get_rect()
    if center:
        rect.center = pos
    else:
        rect.topleft = pos
    if shadow:
        sh = font.render(value, True, (0, 0, 0))
        surface.blit(sh, (rect.x + 2, rect.y + 2))
    surface.blit(label, rect)
    return rect
