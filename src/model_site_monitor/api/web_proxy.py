"""把 /s/ 反代到本机 Web 工程，并要求先登录。"""

from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode
from urllib.request import ProxyHandler, Request as UrlRequest, build_opener

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select

from model_site_monitor.core.auth import logged_in
from model_site_monitor.core.check_token import apply_check_cookie, has_service_check, query_has_check_token
from model_site_monitor.core.service import AppError
from model_site_monitor.db.models import WebApp
from model_site_monitor.db.session import session_scope

router = APIRouter()
_OPENER = build_opener(ProxyHandler({}))
_SKIP_REQUEST = {"host", "content-length", "connection", "cookie", "accept-encoding", "x-service-token"}
_SKIP_RESPONSE = {"content-encoding", "transfer-encoding", "connection", "content-length"}


@router.api_route("/s/{name}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@router.api_route("/s/{name}/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_web_app(name: str, request: Request, path: str = "") -> Response:
    """登录后把请求转到对应 Web 工程。未登录时浏览器跳到登录页。"""
    if not path and not request.url.path.endswith("/"):
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"/s/{name}/{query}", status_code=302)
    checked = has_service_check(request)
    if not logged_in(request) and not checked:
        if request.method in {"GET", "HEAD"}:
            redirect = request.url.path
            if request.url.query:
                redirect += f"?{request.url.query}"
            return RedirectResponse(url=f"/login?redirect={redirect}", status_code=302)
        raise AppError(401, "请先登录")
    if checked and query_has_check_token(request) and request.method in {"GET", "HEAD"}:
        response = RedirectResponse(url=_url_without_token(request), status_code=302)
        apply_check_cookie(response)
        return response
    port = _app_port(name)
    target = f"http://127.0.0.1:{port}/{path}"
    query = _forward_query(request)
    if query:
        target += f"?{query}"
    body = await request.body()
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in _SKIP_REQUEST and not _is_check_authorization(key, value, checked)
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
            result = Response(content=payload, status_code=response.status, headers=out_headers)
            if checked:
                apply_check_cookie(result)
            return result
    except HTTPError as exc:
        payload = exc.read()
        out_headers = {
            key: value
            for key, value in exc.headers.items()
            if key.lower() not in _SKIP_RESPONSE
        }
        result = Response(content=payload, status_code=exc.code, headers=out_headers)
        if checked:
            apply_check_cookie(result)
        return result
    except URLError as exc:
        raise AppError(502, "服务暂时不可用") from exc


def _url_without_token(request: Request) -> str:
    """自检落地后去掉地址栏中的令牌，后续改走 Cookie。"""
    query = [(key, value) for key, value in parse_qsl(request.url.query, keep_blank_values=True) if key != "token"]
    if not query:
        return request.url.path
    return f"{request.url.path}?{urlencode(query)}"


def _is_check_authorization(key: str, value: str, checked: bool) -> bool:
    """自检请求里的 Bearer 令牌不转给上游。"""
    if not checked or key.lower() != "authorization":
        return False
    return value.lower().startswith("bearer ")


def _forward_query(request: Request) -> str:
    """转发给上游时去掉自检令牌，避免业务服务看到该参数。"""
    items = parse_qsl(request.url.query, keep_blank_values=True)
    if query_has_check_token(request):
        items = [(key, value) for key, value in items if key != "token"]
    return urlencode(items)


def _app_port(name: str) -> int:
    """读取 Web 工程的本机端口。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is None:
            raise AppError(404, "服务不存在")
        return app.port
