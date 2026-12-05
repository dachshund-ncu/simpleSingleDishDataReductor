"""Generate native installer icons from the packaged application SVG."""

import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys

from release_assets import ROOT, read_version


def png_icon(size):
    from PyQt6.QtCore import QBuffer, QIODevice, QRectF, Qt
    from PyQt6.QtGui import QImage, QPainter
    from PyQt6.QtSvg import QSvgRenderer

    svg = ROOT / "src/simpleSingleDishDataReductor/UI/icons/deathstardeleter.svg"
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise ValueError(f"Invalid application icon: {svg}")
    renderer.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    data = QBuffer()
    data.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(data, "PNG"):
        raise RuntimeError("Qt failed to encode the application icon")
    return bytes(data.data())


def windows_metadata(output):
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [png_icon(size) for size in sizes]
    offset = 6 + 16 * len(sizes)
    with (output / "ssddr.ico").open("wb") as icon:
        icon.write(struct.pack("<HHH", 0, 1, len(sizes)))
        for size, data in zip(sizes, images, strict=True):
            icon.write(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
            offset += len(data)
        icon.writelines(images)

    version = read_version()
    parts = [int(value) for value in version.split(".")]
    numbers = tuple(parts + [0] * (4 - len(parts)))
    (output / "version.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers!r}, prodvers={numbers!r},
                    mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904b0', [
    StringStruct('CompanyName', 'Nicolaus Copernicus University'),
    StringStruct('FileDescription', 'Simple Single Dish Data Reductor'),
    StringStruct('FileVersion', {version!r}),
    StringStruct('OriginalFilename', 'ssddr.exe'),
    StringStruct('ProductName', 'Simple Single Dish Data Reductor'),
    StringStruct('ProductVersion', {version!r})
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
""", encoding="utf-8")


def macos_icon(output):
    iconset = output / "ssddr.iconset"
    iconset.mkdir()
    for size in (16, 32, 128, 256, 512):
        (iconset / f"icon_{size}x{size}.png").write_bytes(png_icon(size))
        (iconset / f"icon_{size}x{size}@2x.png").write_bytes(png_icon(size * 2))
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(output / "ssddr.icns")], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtGui import QGuiApplication

    app = QGuiApplication([sys.argv[0]])
    if sys.platform == "win32":
        windows_metadata(args.output)
    elif sys.platform == "darwin":
        macos_icon(args.output)
    else:
        parser.error("Native installer icons are generated on Windows or macOS")
    app.quit()


if __name__ == "__main__":
    main()
