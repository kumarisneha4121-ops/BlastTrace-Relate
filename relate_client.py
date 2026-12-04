"""Relate connection kept on one thread (the SDK is thread-affine)."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
import relate


class RelateClient:
    def __init__(self, db_path=None, read_only=False):
        path = str(db_path or (Path(__file__).parent / "data" / "blasttrace.rl"))
        if path != ":memory:":
            path = str(Path(path).resolve())
            if not read_only:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.read_only = read_only
        self._lock = Lock()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
        self._conn = None
        self._closed = False

    def _fetch(self, query, parameters):
        if self._conn is None:
            self._conn = relate.connect(self.path, read_only=self.read_only)
        return self._conn.execute(query, parameters or {}).fetchall()

    def fetch(self, query, parameters=None):
        with self._lock:
            if self._closed:
                raise RuntimeError("Relate client is closed")
            return self._worker.submit(self._fetch, query, parameters).result()

    def close(self):
        with self._lock:
            if self._closed:
                return
            try:
                if self._conn is not None:
                    self._worker.submit(lambda: self._conn.close()).result()
            finally:
                self._closed = True
                self._worker.shutdown(wait=True)
