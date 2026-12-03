import base64, io
import mss
from PIL import Image


def screenshot(fmt="jpeg", quality=60, max_width=1280):
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        raw = sct.grab(monitor)
    image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    if max_width and image.width > max_width:
        image = image.resize((max_width, image.height * max_width // image.width), Image.BILINEAR)

    buffer = io.BytesIO()
    if fmt == "png":
        image.save(buffer, "PNG")
    else:
        fmt = "jpeg"
        image.save(buffer, "JPEG", quality=int(quality))
    return {
        "ok": True,
        "formato": fmt,
        "tela_x": monitor["left"], "tela_y": monitor["top"],
        "tela_largura": monitor["width"], "tela_altura": monitor["height"],
        "dados": base64.b64encode(buffer.getvalue()).decode("ascii"),
    }
