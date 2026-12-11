import os
from pathlib import Path
from threading import Event, Thread


def resident_kib(pid):
    for line in (Path("/proc") / str(pid) / "status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return 0


def process_tree(root):
    pending = [root]
    seen = set()
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        try:
            yield pid, resident_kib(pid)
            for thread in (Path("/proc") / str(pid) / "task").iterdir():
                pending.extend(map(int, (thread / "children").read_text().split()))
        except (FileNotFoundError, ProcessLookupError):
            continue


class MemorySampler:
    def __enter__(self):
        self.coordinator_kib = self.tree_kib = 0
        self.stopped = Event()
        self.thread = Thread(target=self.measure)
        self.thread.start()
        return self

    def measure(self):
        while True:
            usage = dict(process_tree(os.getpid()))
            self.coordinator_kib = max(self.coordinator_kib, usage.get(os.getpid(), 0))
            self.tree_kib = max(self.tree_kib, sum(usage.values()))
            if self.stopped.wait(0.05):
                return

    def __exit__(self, *_):
        self.stopped.set()
        self.thread.join()
