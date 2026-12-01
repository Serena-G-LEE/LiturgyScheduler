"""Executable dependency probe used by the PowerShell bootstrap before app startup."""
import argparse
import importlib
import json
import sys

REQUIRED = ('sqlite3', 'ssl', 'zipfile', 'xml.etree.ElementTree', 'urllib.request',
            'http.server', 'hashlib', 'ctypes', 'venv', 'msvcrt')


def inspect_environment(gui=False):
    result = {'ok': True, 'executable': sys.executable, 'base_prefix': sys.base_prefix,
              'version': '.'.join(map(str, sys.version_info[:3])), 'checks': {}, 'errors': []}
    if not ((3, 11) <= sys.version_info[:2] < (3, 15)):
        result['errors'].append('Python 3.11~3.14 is required; the bundled installer uses 3.14.10.')
    for module in REQUIRED:
        try:
            importlib.import_module(module)
            result['checks'][module] = True
        except Exception as exc:
            result['checks'][module] = False
            result['errors'].append(f'{module}: {exc}')
    if gui:
        try:
            import os
            os.environ['QT_QUICK_CONTROLS_STYLE'] = 'FluentWinUI3'
            import PySide6
            from PySide6.QtQml import QQmlApplicationEngine
            from PySide6.QtWidgets import QApplication
            if PySide6.__version__ != '6.10.2':
                raise RuntimeError('PySide6 6.10.2 is required.')
            application = QApplication.instance() or QApplication(['environment-check'])
            engine = QQmlApplicationEngine()
            engine.loadData(b'import QtQuick\nimport QtQuick.Controls\nWindow { width: 64; height: 64; visible: false; Button { text: "OK" } }')
            application.processEvents()
            if not engine.rootObjects():
                raise RuntimeError('Qt Quick / FluentWinUI3 screen check failed.')
            result['checks']['Qt Quick window'] = True
            result['checks']['PySide6'] = PySide6.__version__
            del engine
            # Check the exact application screen and entry-point resource path, too.
            import tempfile
            from pathlib import Path
            from modern_app import build_window, dispose_window
            runtime = Path(__file__).resolve().parent.parent / 'runtime'
            runtime.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='screen_check_', dir=runtime) as temporary:
                _, screen, bridge = build_window(Path(temporary), show=False)
                try:
                    application.processEvents()
                    if not screen.rootObjects():
                        raise RuntimeError('Application screen did not load.')
                    result['checks']['Application screen'] = True
                finally:
                    dispose_window(screen, bridge)
            application.quit()
        except Exception as exc:
            result['checks']['Qt Quick window'] = False
            result['errors'].append(f'PySide6 / Qt Quick: {exc}')
    result['ok'] = not result['errors']
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--gui', action='store_true')
    options = parser.parse_args()
    result = inspect_environment(options.gui)
    print(json.dumps(result, ensure_ascii=True))
    sys.exit(0 if result['ok'] else 1)
