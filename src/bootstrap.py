"""Prepare Tcl resources locally when the installed Python ships them as ZIPs."""
import os
import sys
import zipfile
from pathlib import Path


def configure_tk():
    root = Path(__file__).resolve().parent.parent
    source = Path(sys.base_prefix) / 'tcl'
    target = root / 'runtime' / 'tcl'
    for prefix, directory, env in (('libtcl', 'tcl_library', 'TCL_LIBRARY'),
                                    ('libtk', 'tk_library', 'TK_LIBRARY')):
        resources = target / directory
        archives = sorted(source.glob(prefix + '*.zip'))
        if archives and not (resources / ('init.tcl' if prefix == 'libtcl' else 'tk.tcl')).exists():
            target.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(archives[-1]) as archive:
                for member in archive.infolist():
                    destination = (target / member.filename).resolve()
                    if not destination.is_relative_to(target.resolve()):
                        raise ValueError('Tcl resource archive path is invalid.')
                archive.extractall(target)
        if archives and resources.exists():
            os.environ[env] = str(resources)
