"""把 /s/ 反代到本机 Web 工程，并要求先登录。"""

from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request as UrlRequest, build_opener

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select

from model_site_monitor.core.auth import logged_in
from model_site_monitor.core.service import AppError
from model_site_monitor.db.models import WebApp
from model_site_monitor.db.session import session_scope

router = APIRouter()
_OPENER = build_opener(ProxyHandler({}))
_SKIP_REQUEST = {"host", "content-length", "connection", "cookie", "accept-encoding"}
_SKIP_RESPONSE = {"content-encoding", "transfer-encoding", "connection", "content-length"}


@router.api_route("/s/{name}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@router.api_route("/s/{name}/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_web_app(name: str, request: Request, path: str = "") -> Response:
    """登录后把请求转到对应 Web 工程。未登录时浏览器跳到登录页。"""
    if not path and not request.url.path.endswith("/"):
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"/s/{name}/{query}", status_code=302)
    if not logged_in(request):
        if request.method in {"GET", "HEAD"}:
            redirect = request.url.path
            if request.url.query:
                redirect += f"?{request.url.query}"
            return RedirectResponse(url=f"/login?redirect={redirect}", status_code=302)
        raise AppError(401, "请先登录")
    port = _app_port(name)
    target = f"http://127.0.0.1:{port}/{path}"
    if request.url.query:
        target += f"?{request.url.query}"
    body = await request.body()
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in _SKIP_REQUEST
    }
    upstream = UrlRequest(target, data=body or None, method=request.method, headers=headers)
    try:
        with _OPENER.open(upstream, timeout=30) as response:
            payload = response.read()
            out_headers = {
                key: value
                for key, value in response.headers.items()
                if key.lower() not in _SKIP_RESPONSE
            }
            return Response(content=payload, status_code=response.status, headers=out_headers)
    except HTTPError as exc:
        payload = exc.read()
        out_headers = {
            key: value
            for key, value in exc.headers.items()
            if key.lower() not in _SKIP_RESPONSE
        }
        return Response(content=payload, status_code=exc.code, headers=out_headers)
    except URLError as exc:
        raise AppError(502, "服务暂时不可用") from exc


def _app_port(name: str) -> int:
    """读取 Web 工程的本机端口。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is None:
            raise AppError(404, "服务不存在")
        return app.port
