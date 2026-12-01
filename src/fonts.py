"""Register bundled fonts for this application only; no Windows installation."""
from pathlib import Path

FONT_DIRECTORY = Path(__file__).resolve().parent.parent / 'assets' / 'fonts' / 'SUIT'
FONT_FILES = ('SUIT-Regular.ttf', 'SUIT-SemiBold.ttf', 'SUIT-Bold.ttf')
_registered = False


def load_application_fonts():
    global _registered
    from PySide6.QtGui import QFontDatabase
    if not _registered:
        if not (FONT_DIRECTORY / 'LICENSE.txt').is_file():
            raise RuntimeError('SUIT 글꼴 라이선스 파일이 없습니다. assets 폴더를 프로그램과 함께 복사해 주세요.')
        for filename in FONT_FILES:
            path = FONT_DIRECTORY / filename
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id < 0:
                raise RuntimeError(f'SUIT 글꼴을 열지 못했습니다: {path}')
            if 'SUIT' not in QFontDatabase.applicationFontFamilies(font_id):
                raise RuntimeError(f'글꼴 종류가 SUIT인지 확인해 주세요: {path}')
        _registered = True
    return 'SUIT'
