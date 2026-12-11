import csv
import os
from contextlib import asynccontextmanager
from itertools import islice
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Settings
from .service import Service
from .storage import StorageFull, binary_output, exclusive

STATIC = Path(__file__).with_name("static")


class Download(FileResponse):
    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            Path(self.path).unlink(missing_ok=True)


def create_app(settings=None):
    @asynccontextmanager
    async def lifespan(app):
        config = settings or Settings.load()
        config.storage_directory.mkdir(parents=True, exist_ok=True)
        with exclusive(config.storage_directory / ".service.lock", nonblocking=True):
            service = Service(config)
            app.state.service = service
            service.start()
            try:
                yield
            finally:
                service.close()

    app = FastAPI(title="Megalodon", lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"]
    )

    @app.middleware("http")
    async def local_requests(request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin access denied"}, status_code=403)
        return await call_next(request)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(StorageFull)
    async def storage_full(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=507)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": exc.args[0]}, status_code=404)

    @app.post("/api/datasets", status_code=201)
    async def upload(request: Request, name: str):
        service = request.app.state.service
        identifier = uuid4().hex
        if not name.strip() or len(name) > 255:
            raise ValueError("Supply a filename of 1 to 255 characters")
        path = service.files.path("datasets", identifier)
        session = service.files.session
        try:
            with binary_output(path, service.settings) as stream:
                async for block in request.stream():
                    if stream.tell() + len(block) > service.settings.max_upload_bytes:
                        raise HTTPException(413, "Upload exceeds the configured limit")
                    await run_in_threadpool(stream.write, block)
            return service.register(identifier, name, path, session)
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    @app.get("/api/datasets")
    def datasets(request: Request):
        service = request.app.state.service
        with service.lock:
            return service.catalog.rows(
                """SELECT * FROM datasets WHERE available=1 AND (size<=? OR session=?)
                                           ORDER BY rowid DESC""",
                (service.settings.persistent_file_bytes, service.files.session),
            )

    @app.post("/api/session/end")
    def end_session(request: Request):
        service = request.app.state.service
        with service.lock:
            service.files.end_session()
        return {"ended": True}

    @app.delete("/api/datasets/{identifier}")
    def delete_dataset(request: Request, identifier: str):
        service = request.app.state.service
        with service.lock:
            service.dataset(identifier)
            if service.files.pinned(identifier):
                raise HTTPException(409, "A queued or running job still needs this dataset")
            service.files.expire("datasets", identifier)
        return {"deleted": True}

    @app.delete("/api/jobs/{identifier}/result")
    def delete_result(request: Request, identifier: str):
        service = request.app.state.service
        with service.lock:
            if not service.job(identifier)["available"]:
                raise HTTPException(409, "Result unavailable")
            service.files.expire("results", identifier)
        return {"deleted": True}

    @app.post("/api/jobs", status_code=202)
    def submit(request: Request, body: dict):
        dataset_id = body.get("dataset_id")
        spec = body.get("spec")
        if not isinstance(dataset_id, str) or not isinstance(spec, dict):
            raise ValueError("Supply a dataset_id and a task specification")
        return request.app.state.service.submit(dataset_id, spec)

    @app.get("/api/jobs")
    def jobs(request: Request):
        return request.app.state.service.catalog.rows(
            "SELECT jobs.*, datasets.name AS dataset_name FROM jobs JOIN datasets "
            "ON jobs.dataset_id=datasets.id ORDER BY jobs.rowid DESC"
        )

    @app.get("/api/jobs/{identifier}")
    def status(request: Request, identifier: str):
        return request.app.state.service.job(identifier)

    def result_path(service, identifier):
        job = service.job(identifier)
        if not job["available"]:
            raise HTTPException(409, "Result unavailable")
        return service.files.path("results", job["id"])

    @app.get("/api/jobs/{identifier}/preview")
    def preview(request: Request, identifier: str):
        service = request.app.state.service
        with service.lock:
            source = result_path(service, identifier).open(newline="", encoding="utf-8")
        with source:
            reader = csv.reader(source)
            return {"columns": next(reader), "rows": list(islice(reader, 100))}

    @app.get("/api/jobs/{identifier}/result")
    def result(request: Request, identifier: str):
        service = request.app.state.service
        with service.lock:
            path = service.root / "scratch" / f"download-{uuid4().hex}.csv"
            os.link(result_path(service, identifier), path)
        return Download(path, filename=f"result-{identifier}.csv", media_type="text/csv")

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="dashboard")
    return app


app = create_app()
