import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from scripts.seed_demo import seed
from src.config import SEED_DEMO
from src.database import engine, upgrade
from src.domain.spec import TITLE
from src.http_support import archive_error, database_error, request_metadata
from src.models import metadata
from src.routes import auth, batches, runs, system
from src.services.archive import ArchiveError


@asynccontextmanager
async def lifespan(_app):
    metadata.create_all(engine)
    upgrade()
    if SEED_DEMO:
        try:
            seed()
        except Exception:
            logging.getLogger(__name__).exception("Could not install demo data")
    yield
    engine.dispose()


app = FastAPI(title=TITLE, lifespan=lifespan, docs_url=None, redoc_url=None)
app.middleware("http")(request_metadata)
app.add_exception_handler(SQLAlchemyError, database_error)
app.add_exception_handler(ArchiveError, archive_error)
for section in (system, auth, batches, runs):
    app.include_router(section.router)
