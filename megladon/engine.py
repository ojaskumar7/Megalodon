from contextlib import ExitStack

from .workers import Worker
from .csvio import chunks, records
from .storage import text_output
from .tasks import TASKS


def run_chunk(path, bounds, columns, spec, destination, settings):
    start, end, _ = bounds
    with path.open("rb") as source, text_output(destination, settings) as output:
        source.seek(start)
        process, _ = TASKS[spec["task"]]
        return process(records(source, end), columns, spec, output)


def execute(path, columns, spec, work, destination, settings, progress):
    pending = []
    parts = []
    processed = skipped = 0
    with ExitStack() as stack:
        workers = [Worker() for _ in range(settings.workers)]
        for worker in workers:
            stack.callback(worker.close)

        def collect():
            nonlocal processed, skipped
            finish, count = pending.pop(0)
            skipped += finish()
            processed += count
            progress(processed, skipped)

        for index, bounds in enumerate(chunks(path, len(columns))):
            part = work / f"{index}.csv"
            parts.append(part)
            worker = workers[index % len(workers)]
            finish = worker.start(run_chunk, (path, bounds, columns, spec), part, settings)
            pending.append((finish, bounds[2]))
            if len(pending) == settings.workers:
                collect()
        while pending:
            collect()
    _, finish_task = TASKS[spec["task"]]
    finish_task(parts, columns, spec, work, destination, settings)
