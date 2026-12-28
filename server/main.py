"""HTTP entry point. Run with: python -m server.main"""
import asyncio
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config, db, llm, resident, stt, tts, ws

HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}

def load_models():
    try:
        stt.load()
        tts.load()
        tts.prepare(ws.SCRIPTED)
    except Exception:
        ws.log.exception("Speech models failed to load. Dehleez cannot listen or speak.")


@asynccontextmanager
async def lifespan(app):
    # In the background: the page opens while the models load.
    jobs = [asyncio.create_task(asyncio.to_thread(load_models)),
            asyncio.create_task(llm.warm_up()), asyncio.create_task(delete_old_messages())]
    yield
    for job in jobs:
        job.cancel()


async def delete_old_messages():
    while True:
        db.purge()
        await asyncio.sleep(600)


app = FastAPI(title="Dehleez", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request, call_next):
    size = request.headers.get("content-length", "")
    if request.method == "POST" and not (size.isdecimal() and int(size) <= config.MAX_MESSAGE_BYTES):
        response = JSONResponse({"code": "bad_message"}, 413)
    else:
        response = await call_next(request)
    response.headers.update(HEADERS)
    return response


@app.exception_handler(auth.Denied)
async def denied(request, reason):
    return JSONResponse({"code": str(reason)}, 403)


@app.get("/health")
async def health():
    return {"ok": True, "stt": stt.ready(), "tts": {lang: tts.ready(lang) for lang in config.VOICES}}


app.include_router(resident.router)
app.add_api_websocket_route("/ws", ws.endpoint)
app.mount("/", StaticFiles(directory=config.ROOT / "web", html=True))


if __name__ == "__main__":
    # One worker: live sessions are held in this process's memory.
    uvicorn.run(app, host=config.HOST, port=config.PORT, ws_max_size=config.MAX_MESSAGE_BYTES,
                ws_ping_interval=10, ws_ping_timeout=10)  # notice a lost phone within 20 seconds
