from pathlib import Path
from PIL import Image

logo_png = Path("utils/logo/logo_finanses.png")
logo_ico = Path("utils/logo/logo_finanses.ico")

img = Image.open(logo_png).convert("RGBA")
img.save(
    logo_ico,
    format="ICO",
    sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)