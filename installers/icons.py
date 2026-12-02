"""Package the existing SIG logo as Android and Windows launcher icons."""
import sys
from pathlib import Path

from PIL import Image


def main(source, staging, drawable):
    with Image.open(source) as image:
        logo = image.convert("RGBA")
    logo.thumbnail((198, 198), Image.Resampling.LANCZOS)
    icon = Image.new("RGBA", (256, 256), "white")
    position = ((icon.width - logo.width) // 2, (icon.height - logo.height) // 2)
    icon.alpha_composite(logo, position)
    icon.save(Path(drawable) / "sig_launcher.png")
    icon.save(Path(staging) / "sig.ico", bitmap_format="bmp",
              sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    main(*sys.argv[1:])
