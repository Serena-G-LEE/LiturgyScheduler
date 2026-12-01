"""Fetch unmodified, pinned SUIT assets and their redistribution license."""
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
DESTINATION = ROOT / 'assets' / 'fonts' / 'SUIT'
VERSION = 'v2.0.5'
BASE = f'https://raw.githubusercontent.com/sun-typeface/SUIT/{VERSION}/'
FILES = {f'SUIT-{weight}.ttf': f'fonts/static/ttf/SUIT-{weight}.ttf'
         for weight in ('Regular', 'SemiBold', 'Bold')}
FILES['LICENSE.txt'] = 'LICENSE'


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    manifest = {'family': 'SUIT', 'version': VERSION,
                'source': 'https://github.com/sun-typeface/SUIT', 'files': {}}
    for name, relative in FILES.items():
        url = BASE + relative
        with urlopen(Request(url, headers={'User-Agent': 'ChangdongLiturgy-font-setup'}), timeout=30) as response:
            content = response.read(2_000_001)
        if len(content) > 2_000_000:
            raise ValueError(f'Unexpected asset size: {name}')
        if name.endswith('.ttf') and content[:4] != b'\x00\x01\x00\x00':
            raise ValueError(f'Invalid TrueType file: {name}')
        if name == 'LICENSE.txt' and b'SIL OPEN FONT LICENSE' not in content:
            raise ValueError('License file did not contain the expected OFL text')
        temporary = DESTINATION / (name + '.download')
        temporary.write_bytes(content)
        temporary.replace(DESTINATION / name)
        manifest['files'][name] = {'url': url, 'sha256': hashlib.sha256(content).hexdigest(), 'bytes': len(content)}
        print(f'{name}: {len(content)} bytes', flush=True)
    (DESTINATION / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
