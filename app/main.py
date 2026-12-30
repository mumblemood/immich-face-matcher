"""FastAPI-App: Routen für die Oberfläche."""
import hashlib
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import UnidentifiedImageError
from pydantic import BaseModel, Field

from app.actions import Actions
from app.catalog import Catalog
from app.config import ConfigError, load_settings
from app.db import ImmichDB, Relevance
from app.errors import CodedError
from app.images import ImageCache, face_crop, photo_with_box
from app.immich_api import ImmichClient, ImmichError
from app.schema import SchemaError, detect_schema
from app.store import LocalStore

STATIC = Path(__file__).parent / "static"
SAVE_FAILED = "Immich ist nicht erreichbar oder hat die Änderung abgelehnt."
Kind = Literal["group", "face"]


class StartupError(CodedError):
    pass


class StillLoading(CodedError):
    """Der Katalog liest noch aus der Datenbank; die Seite zeigt solange den Fortschritt."""


@dataclass
class Context:
    db: object
    api: object
    store: LocalStore
    cache: ImageCache
    actions: Actions
    catalog: object


def fixed_context(db, api, store, cache, catalog) -> Callable[[], Context]:
    ctx = Context(db, api, store, cache, Actions(db, api, store), catalog)
    return lambda: ctx


class RetryingContext:
    """Baut den Kontext beim ersten Zugriff und versucht es nach einem Fehlschlag später erneut.

    So erholt sich das Tool von selbst, wenn Immich oder die Datenbank beim Start der NAS
    noch nicht bereit waren.
    """

    def __init__(self, build: Callable[[], Context], min_interval: float = 5.0):
        self._build, self._min_interval = build, min_interval
        self._lock = threading.Lock()
        self._ctx: Context | None = None
        self._error: StartupError | None = None
        self._last_try = 0.0

    def __call__(self) -> Context:
        with self._lock:
            if self._ctx is not None:
                return self._ctx
            if self._error is not None and time.monotonic() - self._last_try < self._min_interval:
                raise self._error
            self._last_try = time.monotonic()
            try:
                self._ctx = self._build()
            except StartupError as exc:
                self._error = exc
                raise
            return self._ctx


def build_context_from_env() -> Context:
    try:
        settings = load_settings()
    except ConfigError as exc:
        raise StartupError(str(exc), exc.code, exc.params) from exc
    api = ImmichClient(settings.immich_url, settings.immich_api_key)
    try:
        owner = api.me()
    except ImmichError as exc:
        if exc.status in (401, 403):
            raise StartupError("Immich lehnt den API-Schlüssel ab. Bitte IMMICH_API_KEY prüfen.",
                               "immich_key_rejected") from exc
        raise StartupError("Immich ist nicht erreichbar. Bitte IMMICH_URL prüfen.", "immich_unreachable") from exc

    def connect() -> psycopg.Connection:
        return psycopg.connect(
            host=settings.db_host, port=settings.db_port, dbname=settings.db_name,
            user=settings.db_user, password=settings.db_password,
            autocommit=True, connect_timeout=10,
            options="-c default_transaction_read_only=on",
        )

    try:
        conn = connect()
        schema = detect_schema(conn)
    except SchemaError as exc:
        raise StartupError(f"Die Immich-Datenbank hat eine unbekannte Form: {exc}", exc.code, exc.params) from exc
    except psycopg.Error as exc:
        raise StartupError("Die Immich-Datenbank ist nicht erreichbar. Bitte DB_HOST, DB_PORT, DB_NAME, "
                           "DB_USER und DB_PASSWORD prüfen.", "db_unreachable") from exc
    try:
        store = LocalStore(settings.data_dir / "face-matcher.db")
        cache = ImageCache(settings.data_dir / "crops")
    except OSError as exc:
        raise StartupError(f"Der Datenordner {settings.data_dir} ist nicht beschreibbar.",
                           "data_dir_not_writable", {"path": str(settings.data_dir)}) from exc
    db = ImmichDB(conn, schema, owner, reconnect=connect)
    catalog = Catalog(db)
    catalog.start()          # liest im Hintergrund; die Seite zeigt solange den Fortschritt
    return Context(db, api, store, cache, Actions(db, api, store), catalog)


class ItemRef(BaseModel):
    kind: Kind
    id: str


class AssignBody(ItemRef):
    person_id: str


class NewPersonBody(ItemRef):
    name: str


class RelevanceBody(BaseModel):
    min_photos: int = Field(ge=0, le=100000, strict=True)
    min_days: int = Field(ge=0, le=100000, strict=True)
    min_months: int = Field(ge=0, le=1200, strict=True)


def _error(status: int, text: str, code: str, params: dict | None = None) -> JSONResponse:
    """Fehlerantwort: deutscher Text als Rückfall, dazu ein Code, den die Oberfläche übersetzt."""
    body = {"error": text, "code": code}
    if params:
        body["params"] = params
    return JSONResponse(body, status_code=status)


def _parse_exclude(raw: str) -> set[tuple[str, str]]:
    out = set()
    for part in raw.split(","):
        kind, _, item_id = part.partition(":")
        if kind in ("group", "face") and item_id:
            out.add((kind, item_id))
    return out


def create_app(get_context: Callable[[], Context]) -> FastAPI:
    app = FastAPI(title="Immich Face Matcher", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(StartupError)
    def startup_failed(request: Request, exc: StartupError):
        return _error(503, str(exc), exc.code, exc.params)

    @app.exception_handler(StillLoading)
    def still_loading(request: Request, exc: StillLoading):
        return _error(503, str(exc), exc.code, exc.params)

    @app.exception_handler(ImmichError)
    def immich_failed(request: Request, exc: ImmichError):
        return _error(502, SAVE_FAILED, "save_failed")

    @app.exception_handler(psycopg.Error)
    def database_failed(request: Request, exc: psycopg.Error):
        return _error(503, "Die Immich-Datenbank antwortet gerade nicht.", "db_busy")

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, exc: RequestValidationError):
        return _error(422, "Ungültige Anfrage.", "invalid_request")

    @app.get("/api/health")
    def health():
        try:
            get_context()
        except StartupError as exc:
            body = {"ok": False, "error": str(exc), "code": exc.code}
            if exc.params:
                body["params"] = exc.params
            return body
        return {"ok": True}

    def ready_catalog(ctx: Context):
        if not ctx.catalog.ready:
            raise StillLoading("Die Daten werden noch aus Immich geladen.", "loading", ctx.catalog.status())
        return ctx.catalog

    @app.get("/api/status")
    def status():
        return get_context().catalog.status()

    @app.get("/api/stats")
    def stats():
        ctx = get_context()
        catalog = ready_catalog(ctx)
        relevance = Relevance(**ctx.store.relevance())
        skipped = ctx.store.skipped()
        remaining = catalog.count_open(skipped, relevance)
        with_skipped = catalog.count_open(frozenset(), relevance)
        unfiltered = catalog.count_open(skipped) if relevance != Relevance() else remaining
        return {**remaining,
                "skipped": with_skipped["total"] - remaining["total"],     # übersprungen, aber relevant
                "hidden": unfiltered["total"] - remaining["total"]}        # vom Relevanz-Filter ausgeblendet

    @app.get("/api/settings")
    def get_settings():
        return get_context().store.relevance()

    @app.put("/api/settings")
    def put_settings(body: RelevanceBody):
        store = get_context().store
        store.set_relevance(body.model_dump())
        return store.relevance()

    @app.get("/api/items")
    def items(limit: int = 5, exclude: str = "", include_skipped: bool = False, first: str = "",
              include_irrelevant: bool = False):
        ctx = get_context()
        catalog = ready_catalog(ctx)
        skip = _parse_exclude(exclude)
        if not include_skipped:
            skip |= ctx.store.skipped()
        limit = max(1, min(limit, 20))
        # "first": eine gerade wieder geöffnete Gruppe (nach Rückgängig) kommt nach vorn
        front = [item for kind, item_id in _parse_exclude(first) if kind == "group"
                 for item in [catalog.group_item(item_id)] if item is not None][:1]
        skip |= {(item.kind, item.id) for item in front}
        relevance = None if include_irrelevant else Relevance(**ctx.store.relevance())
        found = front + catalog.open_items(limit, skip, relevance)[: limit - len(front)]
        suggestions = catalog.suggest_many(found)
        names = {s.person_id: catalog.name(s.person_id) for group in suggestions for s in group}
        return [{
            "kind": item.kind, "id": item.id, "face_count": item.face_count,
            "samples": [{"face_id": ref.face_id, "asset_id": ref.asset_id} for ref in item.samples],
            "suggestions": [{"person_id": s.person_id, "name": names[s.person_id], "percent": s.percent}
                            for s in group if names[s.person_id]],
        } for item, group in zip(found, suggestions)]

    @app.get("/api/people")
    def people(q: str = ""):
        return [{"id": pid, "name": name} for pid, name in get_context().db.named_people(q)]

    @app.post("/api/assign")
    def assign(body: AssignBody):
        ctx = get_context()
        faces = ctx.catalog.sample_faces(body.kind, body.id)       # vor dem Umhängen lesen
        action_id = ctx.actions.assign(body.kind, body.id, body.person_id)
        ctx.catalog.forget(body.kind, body.id)
        ctx.catalog.learn(body.person_id, faces, (body.kind, body.id), None)
        return {"action_id": action_id}

    @app.post("/api/new-person")
    def new_person(body: NewPersonBody):
        ctx = get_context()
        faces = ctx.catalog.sample_faces(body.kind, body.id)
        try:
            action_id, person_id = ctx.actions.new_person(body.kind, body.id, body.name)
        except ValueError as exc:
            return _error(422, str(exc), "name_missing")
        ctx.catalog.forget(body.kind, body.id)
        ctx.catalog.learn(person_id, faces, (body.kind, body.id), body.name.strip())
        return {"action_id": action_id, "person_id": person_id}

    @app.post("/api/skip")
    def skip(body: ItemRef):
        get_context().store.skip(body.kind, body.id)
        return {"ok": True}

    @app.post("/api/skipped/clear")
    def clear_skipped():
        get_context().store.clear_skipped()
        return {"ok": True}

    @app.post("/api/undo")
    def undo():
        ctx = get_context()
        undone = ctx.actions.undo()
        if undone is None:
            return {"undone": False}
        reopened = undone["reopened"]
        ctx.catalog.unlearn((undone["kind"], undone["item_id"]))
        if undone["type"] in ("name", "create"):
            ctx.catalog.drop_person(undone["target"])      # die Person gibt es so nicht mehr
        if reopened:
            ctx.catalog.reopen(reopened)
        return {"undone": True, "kind": undone["kind"], "id": undone["item_id"],
                "reopened": {"kind": "group", "id": reopened} if reopened else None}

    def _face_image(face_id: str, render) -> bytes | None:
        ctx = get_context()
        info = ctx.db.face(face_id)
        if info is None:
            return None
        try:
            return render(info, ctx.api.asset_preview(info.asset_id))
        except (ImmichError, UnidentifiedImageError, OSError):
            return None

    @app.get("/api/face/{face_id}/crop.jpg")
    def crop(face_id: str):
        cache = get_context().cache
        data = cache.get(face_id)
        if data is None:
            data = _face_image(face_id, face_crop)
            if data is None:
                return _error(404, "Bild fehlt.", "image_missing")
            cache.put(face_id, data)
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/face/{face_id}/photo.jpg")
    def photo(face_id: str):
        data = _face_image(face_id, photo_with_box)
        if data is None:
            return _error(404, "Bild fehlt.", "image_missing")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/person/{person_id}/thumb.jpg")
    def person_thumb(person_id: str):
        try:
            data = get_context().api.person_thumbnail(person_id)
        except ImmichError:
            return _error(404, "Bild fehlt.", "image_missing")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

    # Skripte und Stil bekommen die Version in die Adresse und werden bei jedem Aufruf beim Server
    # nachgefragt. So mischt ein Browser nach einem Update nie altes Skript mit neuer Seite.
    version = hashlib.sha256(b"".join(path.read_bytes() for path in sorted(STATIC.iterdir()))).hexdigest()[:12]
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "i18n.js", "app.js"):
        page = page.replace(f'"/static/{name}"', f'"/static/{name}?v={version}"')

    @app.get("/")
    def index():
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    class FreshStaticFiles(StaticFiles):
        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "no-cache"
            return response

    app.mount("/static", FreshStaticFiles(directory=STATIC), name="static")
    return app


def warm_up(get_context: Callable[[], Context]) -> threading.Thread:
    """Baut den Kontext schon beim Start des Containers, damit das Einlesen nicht erst
    beginnt, wenn jemand die Seite öffnet. Scheitert es, versucht es der nächste Aufruf erneut."""
    def run():
        try:
            get_context()
        except StartupError:
            pass

    thread = threading.Thread(target=run, name="warm-up", daemon=True)
    thread.start()
    return thread


def build_app() -> FastAPI:
    """Einstiegspunkt für uvicorn: `uvicorn app.main:build_app --factory`."""
    provider = RetryingContext(build_context_from_env)
    warm_up(provider)
    return create_app(provider)
