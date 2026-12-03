import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from buildberry.hub.store import Store

THREADS = 8


def test_threads_can_open_a_new_store_at_once(tmp_path: Path) -> None:
    """Such as two lookups before anything was ever saved."""
    start = threading.Barrier(THREADS)

    def open_and_close(folder: Path) -> None:
        start.wait()
        with closing(Store(folder)):
            pass

    with ThreadPoolExecutor(THREADS) as threads:
        for number in range(150):
            folder = tmp_path / str(number)
            folder.mkdir()
            list(threads.map(open_and_close, [folder] * THREADS))
