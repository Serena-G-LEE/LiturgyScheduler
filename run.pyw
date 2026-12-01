"""Double-click entry point; keeps all application state under this directory."""
import ctypes
import msvcrt
import os
import sys
import traceback
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
sys.path.insert(0, str(root / 'src'))
(root / 'data').mkdir(exist_ok=True)
(root / 'logs').mkdir(exist_ok=True)
lock = (root / 'data' / 'application.lock').open('a+b')
lock.seek(0)
if not lock.read(1):
    lock.write(b'1')
    lock.flush()
lock.seek(0)
try:
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
except OSError:
    ctypes.windll.user32.MessageBoxW(None, '프로그램이 이미 실행 중입니다. 열려 있는 창을 확인하세요.', '청년 전례 편성', 0)
    sys.exit(0)

try:
    from modern_app import main
    main()
except Exception:
    (root / 'logs' / 'startup-error.log').write_text(traceback.format_exc(), encoding='utf-8')
    ctypes.windll.user32.MessageBoxW(None, '프로그램을 시작하지 못했습니다. logs 폴더의 startup-error.log를 확인하세요.', '청년 전례 편성', 16)
finally:
    lock.seek(0)
    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    lock.close()
