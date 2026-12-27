"""Runtime settings for the hosted workspace."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

SECRETS = Path("/etc/secrets")
_model_lock = Lock()


def secret(name: str) -> str | None:
    """Prefer explicit environment settings, then Docker runtime secret files."""
    if name in os.environ:
        return os.environ[name]
    path = SECRETS / name
    if os.getenv("RENDER") and path.is_file():
        return path.read_text(encoding="utf8").strip()
    return None


@contextmanager
def memory_slot(release: Callable[[], None] | None = None) -> Iterator[None]:
    """On small hosts, keep large native model allocations from overlapping."""
    if os.getenv("RESOLVEIQ_LOW_MEMORY") != "1":
        yield
        return
    with _model_lock:
        try:
            yield
        finally:
            if release is not None:
                release()
