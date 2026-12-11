from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import logging
from multiprocessing import get_context

log = logging.getLogger(__name__)


class Worker:
    """A crash in one lane must leave the other workers and their futures intact."""

    def __init__(self):
        self.pool = self.new_pool()

    @staticmethod
    def new_pool():
        return ProcessPoolExecutor(1, mp_context=get_context("spawn"))

    def start(self, function, args, part, settings):
        def attempt(index):
            path = part.with_suffix(f".attempt-{index}")
            return self.pool.submit(function, *args, path, settings), path

        try:
            future, path = attempt(1)
        except BrokenProcessPool:
            self.replace_pool()
            future, path = attempt(2)
            return lambda: self.publish(future, path, part)

        def finish():
            try:
                return self.publish(future, path, part)
            except Exception:
                path.unlink(missing_ok=True)
                log.warning("Retrying chunk %s", part.name, exc_info=True)
                self.replace_pool()
                retry, retry_path = attempt(2)
                return self.publish(retry, retry_path, part)

        return finish

    @staticmethod
    def publish(future, path, part):
        result = future.result()
        path.replace(part)
        return result

    def replace_pool(self):
        self.close()
        self.pool = self.new_pool()

    def close(self):
        self.pool.shutdown(cancel_futures=True)
