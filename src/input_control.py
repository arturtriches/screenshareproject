from pynput.keyboard import Controller as KeyboardController, Key
from pynput.mouse import Button, Controller as MouseController

mouse = MouseController()
keyboard = KeyboardController()

BUTTONS = {
    "esq": Button.left,
    "dir": Button.right,
    "meio": Button.middle,
}

KEY_ALIASES = {
    "control": "ctrl",
    "win": "cmd",
    "super": "cmd",
    "return": "enter",
    "escape": "esc",
    "del": "delete",
    "pgup": "page_up",
    "pgdn": "page_down",
    "espaco": "space",
}


def parse_key(name):
    name = name.strip().lower()
    if len(name) == 1:
        return name
    name = KEY_ALIASES.get(name, name)
    key = getattr(Key, name, None)
    if not isinstance(key, Key):
        raise ValueError(f"tecla desconhecida: {name}")
    return key


def current_position():
    x, y = mouse.position
    return {"x": int(x), "y": int(y)}


def mouse_move(x, y, absolute=True):
    x, y = int(x), int(y)
    if absolute:
        mouse.position = (x, y)
    else:
        mouse.move(x, y)
    return {"ok": True, **current_position()}


def mouse_click(button_name="esq", double=False):
    button = BUTTONS.get(button_name)
    if button is None:
        return {"ok": False, "erro": f"botao invalido: {button_name} (use esq, dir ou meio)"}
    mouse.click(button, 2 if double else 1)
    return {"ok": True, **current_position()}


def mouse_scroll(dx=0, dy=0):
    mouse.scroll(int(dx), int(dy))
    return {"ok": True}


def key_text(text):
    if not text:
        return {"ok": False, "erro": "texto vazio"}
    keyboard.type(text)
    return {"ok": True, "caracteres": len(text)}


def key_combo(names):
    if not names:
        return {"ok": False, "erro": "combinacao vazia"}
    keys = [parse_key(name) for name in names]
    pressed = []
    try:
        for key in keys:
            keyboard.press(key)
            pressed.append(key)
    finally:
        for key in reversed(pressed):
            keyboard.release(key)
    return {"ok": True}
