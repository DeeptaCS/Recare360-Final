import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.db import SessionLocal, check_connection
from app.routers import analytics, auth, clinical, discharge, followups, patients, predictions, reminders, system, worklist
from app.services import tasks

log = logging.getLogger("recare")
scheduler = BackgroundScheduler()


def scheduled_scan():
    db = SessionLocal()
    try:
        res = tasks.scan(db)
        db.commit()
        log.info("scheduled task scan: %s", res)
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("scheduled scan failed")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_connection()            # fail fast with troubleshooting instructions; never fall back to dummy data
    scheduler.add_job(scheduled_scan, "interval", minutes=5, id="task-scan", replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="ReCare 360 API", version="1.0.0", lifespan=lifespan,
              description="Clinical decision-support prototype. Not an autonomous diagnostic or treatment system.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",")],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
for r in (auth, patients, predictions, worklist, clinical, followups, discharge, analytics, reminders, system):
    app.include_router(r.router)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/api/health")
def health():
    from app.ml.inference import artifact_path
    try:
        check_connection()
        db = "ok"
    except Exception as e:  # noqa: BLE001
        db = f"error: {e}"
    return {"status": "ok" if db == "ok" else "degraded", "database": db, "model_artifact": artifact_path().exists()}
