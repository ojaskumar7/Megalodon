import fcntl
import io
import shutil
from contextlib import contextmanager
from pathlib import Path


class StorageFull(OSError):
    pass


@contextmanager
def exclusive(path, nonblocking=False):
    with path.open("a+b") as lock:
        flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
        fcntl.flock(lock, flags)
        yield


def available(settings):
    root = settings.storage_directory
    used = 0
    seen = set()
    for path in root.rglob("*"):
        try:
            if path.is_file():
                stat = path.stat()
                inode = (stat.st_dev, stat.st_ino)
                if inode not in seen:
                    used += stat.st_size
                    seen.add(inode)
        except FileNotFoundError:
            continue
    return min(
        settings.disk_budget_bytes - used,
        shutil.disk_usage(root).free - settings.free_reserve_bytes,
    )


def journal_allowance(root):
    database = root / "catalog.sqlite"
    # A rollback transaction can journal an entire existing database plus page headers.
    return (database.stat().st_size * 2 if database.exists() else 0) + 65_536


class ArtifactFile(io.FileIO):
    def __init__(self, path, settings):
        super().__init__(path, "xb")
        self.settings = settings

    def write(self, data):
        root = self.settings.storage_directory
        with exclusive(root / ".quota.lock"):
            if len(data) + journal_allowance(root) > available(self.settings):
                raise StorageFull("Disk budget or free-space reserve reached")
            return super().write(data)


def binary_output(path, settings):
    return io.BufferedWriter(ArtifactFile(path, settings), buffer_size=512 * 1024)


def text_output(path: Path, settings):
    return io.TextIOWrapper(binary_output(path, settings), encoding="utf-8", newline="")
