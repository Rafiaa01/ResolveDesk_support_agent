from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.core.log_config import configure_logging
from src.mcp_server.server import mcp as read_mcp
from src.mcp_server.server import mcp_app as read_mcp_app
from src.mcp_server.write_server import mcp as write_mcp
from src.mcp_server.write_server import mcp_app as write_mcp_app
from src.rag.pipeline import warm_up
from src.routes.chat import router as chat_router
from src.routes.jwt_route import router as auth_router
from src.routes.manager import router as manager_router
from src.routes.session_routes import router as session_router
from src.routes.support_agent import router as support_router
from src.store.json_store import initialize_store

configure_logging()
initialize_store()  # copies data/ into state/ only where a file is missing
warm_up()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(read_mcp.session_manager.run())
        await stack.enter_async_context(write_mcp.session_manager.run())
        yield


app = FastAPI(
    title="ResolveDesk API",
    description="Kettle & Coil Customer Support API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/", tags=["Home"])
def home():
    return {
        "message": "Welcome to ResolveDesk API"
    }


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
app.include_router(manager_router)
app.include_router(support_router)  


app.mount("/mcp", read_mcp_app)
app.mount("/write-mcp", write_mcp_app)