"""应用入口。"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from starlette.middleware.sessions import SessionMiddleware

from model_site_monitor.api.admin import admin_router, auth_router
from model_site_monitor.api.proxy import router as proxy_router
from model_site_monitor.api.web_proxy import router as web_proxy_router
from model_site_monitor.api.routes import api_router, router
from model_site_monitor.api.schemas import Result
from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.agent_status import bootstrap_agent_docs
from model_site_monitor.core.mcp_proxy import discovery_loop
from model_site_monitor.core.mcp_token import bind_legacy_admin_token
from model_site_monitor.core.service import AppError, ensure_admin, run_scan
from model_site_monitor.db.session import init_db
from model_site_monitor.mcp_app import mcp_http_app, mcp_server

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """初始化数据库、管理员，并启动定时扫描。"""
    settings = get_settings()
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    # 日志落到数据目录，随进程保留最近几个文件
    logger.add(Path(settings.data_dir) / "app.log", rotation="10 MB", retention=5, encoding="utf-8")
    init_db()
    ensure_admin(settings)
    bind_legacy_admin_token(settings)
    try:
        await asyncio.to_thread(run_scan, settings)
    except Exception as exc:
        logger.exception("启动扫描失败 error={}", exc)
    try:
        await asyncio.to_thread(bootstrap_agent_docs)
    except Exception as exc:
        logger.exception("补记 AGENT.md 状态失败 error={}", exc)
    # 挂载的 MCP 子应用不会自己启动会话管理器
    async with mcp_server.session_manager.run():
        stop = asyncio.Event()
        task = asyncio.create_task(_scan_loop(stop))
        discovery = asyncio.create_task(discovery_loop(stop))
        try:
            yield
        finally:
            stop.set()
            discovery.cancel()
            await asyncio.gather(discovery, return_exceptions=True)
            await task


app = FastAPI(title="模型站点监测", docs_url=None, redoc_url=None, lifespan=lifespan)
class _McpPathAlias:
    """把 /mcp 改写成 /mcp/，避免 POST 被斜杠重定向拒掉。"""

    def __init__(self, app):
        """保存下游应用。"""
        self.app = app

    async def __call__(self, scope, receive, send):
        """只改写精确的 /mcp 路径。"""
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            if isinstance(scope.get("raw_path"), (bytes, bytearray)):
                scope["raw_path"] = b"/mcp/"
        await self.app(scope, receive, send)


app.add_middleware(
    SessionMiddleware,
    secret_key=get_settings().session_secret,
    session_cookie="model_site_session",
    max_age=12 * 60 * 60,
    same_site="lax",
    https_only=False,
)
app.add_middleware(_McpPathAlias)
app.include_router(router)
app.include_router(api_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(proxy_router)
app.include_router(web_proxy_router)
app.mount("/mcp", mcp_http_app)


@app.get("/health")
def health() -> dict[str, str]:
    """健康检查。不要求登录。"""
    return {"status": "up"}


@app.exception_handler(HTTPException)
def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    """保留框架自己的 404 等状态，避免被统一成 500。"""
    body = Result(code=exc.status_code, message=str(exc.detail), data=None)
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


@app.exception_handler(AppError)
def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    """把业务错误转成统一响应。"""
    body = Result(code=exc.status_code, message=exc.message, data=None)
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


@app.exception_handler(RequestValidationError)
def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """参数不合法时返回 422。"""
    body = Result(code=422, message="请求参数不正确", data=None)
    return JSONResponse(status_code=422, content=body.model_dump())


@app.exception_handler(Exception)
def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    """记录未捕获异常并返回 500。"""
    logger.exception("接口异常 path={} error={}", request.url.path, exc)
    body = Result(code=500, message="服务内部错误", data=None)
    return JSONResponse(status_code=500, content=body.model_dump())


def _mount_frontend() -> None:
    """挂载打包后的管理页面。没有产物时只提供接口。"""
    if not STATIC_DIR.is_dir():
        return
    assets = STATIC_DIR / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}")
    def frontend(full_path: str) -> FileResponse:
        """返回前端页面。接口和健康检查以外的路径回到首页。"""
        if full_path == "p" or full_path.startswith("p/") or full_path == "s" or full_path.startswith("s/"):
            raise HTTPException(status_code=404, detail="文件不存在")
        candidate = (STATIC_DIR / full_path).resolve()
        if candidate.is_file() and STATIC_DIR.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")


async def _scan_loop(stop: asyncio.Event) -> None:
    """按配置间隔重复扫描。停止事件置位后退出。"""
    settings = get_settings()
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.scan_interval_seconds)
            return
        except TimeoutError:
            pass
        try:
            await asyncio.to_thread(run_scan, settings)
        except Exception as exc:
            logger.exception("定时扫描失败 error={}", exc)


_mount_frontend()
