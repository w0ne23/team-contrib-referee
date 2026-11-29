from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db
from .analyses import router as analyses_router
from .config import get_settings

app = FastAPI(title="Team Contrib Referee", version="0.1.0")
app.include_router(analyses_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    """ALB 헬스체크용. DB까지 닿아야 200을 돌려준다."""
    if db.ping():
        return {"status": "ok", "db": "ok"}
    return JSONResponse(status_code=503, content={"status": "degraded", "db": "unreachable"})
