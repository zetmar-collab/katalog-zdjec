from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap, QTransform


def pil_to_pixmap(img):
    data = img.tobytes('raw', 'RGB')
    qimage = QImage(data, img.width, img.height, 3 * img.width, QImage.Format_RGB888)
    return QPixmap.fromImage(qimage.copy())


def rotated(pixmap, degrees):
    if not degrees:
        return pixmap
    return pixmap.transformed(QTransform().rotate(degrees), Qt.SmoothTransformation)
