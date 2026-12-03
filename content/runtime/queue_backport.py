"""Install the upstream queue fixes only on the affected LandPPT v0.5.1 sources.

sligter/LandPPT fa09fbce80bbaa293252c33c3c6256312dfd15b5 waits for durable
metadata before enqueueing. d10aa501fe08fc18ecbdd7d680ad1d44e0586f02 keeps
polling from overwriting terminal task state. The two Apache-2.0 modules in
queue-0.5.1/ are byte-for-byte copies from the latter revision, with its license.
"""

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


MODULES = {
    "background_tasks.py": (
        "740ecb486c511dede8b215761b9b74af1aa369991a75da66a3493024ee62dc36",
        "33d6d93e0aefd47002be2bc8cc368851689dd1f41549a3bcfec03cc109131c4b",
    ),
    "task_store.py": (
        "4da6d7cf979dfb847e45a7f77a57c871e6d030b1e725acaa1f5b5703e622e043",
        "ba68701b933d5fefc16a2dd86789392d8cf36bba05bcfd25fce25d9bee9ce597",
    ),
}


def install(landppt):
    if (landppt / "__init__.py").read_text().strip() != '__version__ = "0.5.1"':
        return
    services = landppt / "services"
    pending = {}
    for name, (before, after) in MODULES.items():
        dest = services / name
        current = hashlib.sha256(dest.read_bytes()).hexdigest()
        if current == after:
            continue
        if current != before:
            return  # An upstream image changed. Preserve the whole module set.
        data = (Path(__file__).parent / "queue-0.5.1" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != after:
            raise RuntimeError(f"Unexpected packaged LandPPT module checksum: {name}")
        pending[dest] = data

    for dest, data in pending.items():
        with NamedTemporaryFile(dir=services, delete=False) as out:
            out.write(data)
        os.replace(out.name, dest)
