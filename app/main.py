import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.routers import targets, schedules, runs
from app.scheduler.loop import scheduler_loop
from app.scheduler.reaper import reaper_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting background tasks...")

    scheduler_task = asyncio.create_task(scheduler_loop(), name="scheduler_loop")
    reaper_task = asyncio.create_task(reaper_loop(), name="reaper_loop")

    yield

    logger.info("Shutting down background tasks...")
    scheduler_task.cancel()
    reaper_task.cancel()

    await asyncio.gather(
        scheduler_task,
        reaper_task,
        return_exceptions=True,
    )
    logger.info("Background tasks stopped")


app = FastAPI(
    title="API Scheduler",
    description="Cron-like HTTP request scheduler",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(targets.router)
app.include_router(schedules.router)
app.include_router(runs.router)


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}