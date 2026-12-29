"""Support ``python -m shiyan`` and the ``shiyan`` console script."""

import os

# PyInstaller worker subprocess entry point: when SHIYAN_WORKER is set,
# skip the main app and run the inference worker directly.
if os.environ.get("SHIYAN_WORKER") == "1":
    from shiyan.stt.worker import _child_main

    raise SystemExit(_child_main())

from shiyan.app import main

__all__ = ["main"]

if __name__ == "__main__":
    raise SystemExit(main())
