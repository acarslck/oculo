"""Application icon loading and SVG rendering."""

from .paths import resolve_resource


def render_svg_icon_png(source_path: str, size: int) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    if size <= 0:
        raise ValueError(f"Icon size must be positive, got {size}")

    renderer = QSvgRenderer(source_path)
    if not renderer.isValid():
        raise ValueError(f"Application icon is not a valid SVG: {source_path}")

    view_box = renderer.viewBoxF()
    if view_box.isEmpty():
        raise ValueError(f"Application icon has an empty view box: {source_path}")

    scale = min(size / view_box.width(), size / view_box.height())
    width = view_box.width() * scale
    height = view_box.height() * scale
    bounds = QRectF((size - width) / 2, (size - height) / 2, width, height)

    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        renderer.render(painter, bounds)
    finally:
        painter.end()

    buffer = QBuffer()
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("Could not open an in-memory buffer for the application icon.")
    if not image.save(buffer, "PNG"):
        raise RuntimeError("Could not encode the rendered application icon as PNG.")
    return bytes(buffer.data())


def get_app_icon():
    from PySide6.QtGui import QIcon, QPixmap

    icon_path = resolve_resource("assests", "images", "oculo_icon_1080.svg")
    pixmap = QPixmap()
    if not pixmap.loadFromData(render_svg_icon_png(icon_path, 512), "PNG"):
        raise RuntimeError(f"Could not load the rendered application icon: {icon_path}")
    return QIcon(pixmap)
