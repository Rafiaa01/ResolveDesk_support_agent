from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.core.log_config import configure_logging
from src.rag.pipeline import warm_up
from src.routes.chat import router as chat_router
from src.routes.jwt_route import router as auth_router
from src.routes.session_routes import router as session_router

configure_logging()
warm_up()
app = FastAPI(
    title="ResolveDesk API",
    description="Kettle & Coil Customer Support API",
    version="1.0.0",
)
@app.get("/", tags=["Home"])
def home():
    return {
        "message": "Welcome to ResolveDesk API"
    }
# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://127.0.0.1:8000",
        
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(session_router)