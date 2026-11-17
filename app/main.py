from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import ROOT_DIR
from app.database import initialize_database
from app.routes import chat, clients, dashboard, leads, tasks
from app.services.task_scheduler import reminder_loop
from app import models  # noqa: F401


@asynccontextmanager
async def lifespan(_: FastAPI):
    (ROOT_DIR / "data").mkdir(exist_ok=True)
    initialize_database()
    scheduler = asyncio.create_task(reminder_loop())
    try:
        yield
    finally:
        scheduler.cancel()
        try:
            await scheduler
        except asyncio.CancelledError:
            pass


app = FastAPI(title="SENIMDI CONSULTING Assistant", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT_DIR / "app" / "static"), name="static")
app.include_router(chat.router)
app.include_router(leads.router)
app.include_router(clients.router)
app.include_router(tasks.router)
app.include_router(dashboard.router)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT_DIR / "app" / "templates" / "index.html")


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/dashboard", include_in_schema=False)
def manager_dashboard():
    return FileResponse(ROOT_DIR / "app" / "templates" / "dashboard.html")
