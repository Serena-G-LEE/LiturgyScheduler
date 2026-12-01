"""Windows desktop entry point: Qt Quick with FluentWinUI3 controls."""
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parent.parent
UI_FILE = Path(__file__).resolve().parent / 'ui' / 'Main.qml'


def build_window(root=None, show=True):
    root = Path(root) if root else ROOT
    os.environ['QT_QUICK_CONTROLS_STYLE'] = 'FluentWinUI3'
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QFont
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtWidgets import QApplication
    from qt_bridge import Bridge
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName('창동성당 청년 전례')
    application.setOrganizationName('ChangdongLiturgy')
    from fonts import load_application_fonts
    application.setFont(QFont(load_application_fonts(), 11))
    bridge = Bridge(root)
    engine = QQmlApplicationEngine()
    errors = []
    engine.warnings.connect(lambda messages: errors.extend(error.toString() for error in messages))
    engine.rootContext().setContextProperty('backend', bridge)
    try:
        if not UI_FILE.is_file():
            raise RuntimeError(f'화면 파일을 찾지 못했습니다: {UI_FILE}')
        if not show:
            engine.setInitialProperties({'visible': False})
        engine.load(QUrl.fromLocalFile(str(UI_FILE)))
        if not engine.rootObjects():
            raise RuntimeError('화면을 열지 못했습니다.\n' + '\n'.join(errors))
        return application, engine, bridge
    except Exception:
        dispose_window(engine, bridge)
        raise


def dispose_window(engine, bridge):
    """Release QML while its backend is still alive, including temporary setup checks."""
    from PySide6.QtCore import QCoreApplication, QEvent
    bridge.timer.stop()
    for window in engine.rootObjects():
        window.setProperty('visible', False)
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    bridge.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def main(root=None):
    application, engine, bridge = build_window(root)
    try:
        return application.exec()
    finally:
        dispose_window(engine, bridge)


if __name__ == '__main__':
    sys.exit(main())
