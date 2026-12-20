"""把 /s/ 反代到本机 Web 工程。登录会话或分享令牌均可访问。"""

from html import escape
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode
from urllib.request import ProxyHandler, Request as UrlRequest, build_opener

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from model_site_monitor.core.access import (
    apply_web_access_cookie,
    request_token,
    token_web_app,
    web_cookie_name,
)
from model_site_monitor.core.auth import logged_in
from model_site_monitor.core.check_token import apply_check_cookie, has_service_check, query_has_check_token
from model_site_monitor.core.service import AppError
from model_site_monitor.core.webapp import require_web_open
from model_site_monitor.db.models import WebApp
from model_site_monitor.db.session import session_scope

router = APIRouter()
_OPENER = build_opener(ProxyHandler({}))
_SKIP_REQUEST = {"host", "content-length", "connection", "cookie", "accept-encoding", "x-service-token"}
_SKIP_RESPONSE = {
    "content-encoding",
    "transfer-encoding",
    "connection",
    "content-length",
    "x-frame-options",
}


@router.api_route("/s/{name}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@router.api_route("/s/{name}/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_web_app(name: str, request: Request, path: str = "") -> Response:
    """校验登录或分享令牌后，把请求转到对应 Web 工程。"""
    if not path and not request.url.path.endswith("/"):
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"/s/{name}/{query}", status_code=302)
    checked = has_service_check(request)
    query_token = request.query_params.get("token", "")
    access_token = ""
    if checked and query_has_check_token(request) and request.method in {"GET", "HEAD"}:
        response = RedirectResponse(url=_url_without_token(request), status_code=302)
        apply_check_cookie(response)
        return response
    if not checked:
        try:
            access_token = _share_token(name, request, query_token)
        except AppError as exc:
            if query_token:
                return _share_error(request, exc)
            access_token = ""
        if query_token and access_token and request.method in {"GET", "HEAD"}:
            response = RedirectResponse(url=_url_without_token(request), status_code=302)
            apply_web_access_cookie(response, name, access_token)
            return response
    if not logged_in(request) and not checked and not access_token:
        if request.method in {"GET", "HEAD"}:
            redirect = request.url.path
            if request.url.query:
                redirect += f"?{request.url.query}"
            return RedirectResponse(url=f"/login?redirect={redirect}", status_code=302)
        raise AppError(401, "请先登录")
    try:
        require_web_open(name)
    except AppError as exc:
        if request.method in {"GET", "HEAD"}:
            return HTMLResponse(_error_page(exc.message), status_code=exc.status_code)
        raise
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
            result = Response(content=payload, status_code=response.status, headers=_proxy_headers(response.headers))
            _apply_visit_cookie(result, name, checked, access_token)
            return result
    except HTTPError as exc:
        payload = exc.read()
        result = Response(content=payload, status_code=exc.code, headers=_proxy_headers(exc.headers))
        _apply_visit_cookie(result, name, checked, access_token)
        return result
    except URLError as exc:
        raise AppError(502, "服务暂时不可用") from exc


def _proxy_headers(headers) -> dict[str, str]:
    """转发上游响应头，并允许门户用 iframe 打开 /s/ 页面。"""
    out: dict[str, str] = {}
    for key, value in headers.items():
        lower = key.lower()
        if lower in _SKIP_RESPONSE:
            continue
        if lower in {"content-security-policy", "content-security-policy-report-only"}:
            value = _drop_frame_ancestors(value)
            if not value:
                continue
        out[key] = value
    return out


def _drop_frame_ancestors(csp: str) -> str:
    """去掉会阻止门户 iframe 嵌入的 frame-ancestors。"""
    parts = []
    for item in csp.split(";"):
        directive = item.strip()
        if not directive:
            continue
        name = directive.split(None, 1)[0].lower()
        if name == "frame-ancestors":
            continue
        parts.append(directive)
    return "; ".join(parts)


def _share_token(name: str, request: Request, query_token: str) -> str:
    """读取并校验当前 Web 服务的分享令牌。没有令牌时返回空字符串。"""
    candidate = request_token(query_token, request.cookies.get(web_cookie_name(name), ""))
    if not candidate:
        return ""
    token_name = token_web_app(candidate)
    if token_name != name:
        raise AppError(401, "分享链接无效")
    return candidate


def _share_error(request: Request, exc: AppError) -> Response:
    """分享令牌无效时，页面请求返回说明，接口请求返回原错误。"""
    if request.method in {"GET", "HEAD"}:
        return HTMLResponse(_error_page(exc.message), status_code=exc.status_code)
    raise exc


def _apply_visit_cookie(response: Response, name: str, checked: bool, access_token: str) -> None:
    """访问成功后写回自检或分享 Cookie。"""
    if checked:
        apply_check_cookie(response)
        return
    if access_token:
        apply_web_access_cookie(response, name, access_token)


def _error_page(message: str) -> str:
    """生成简单的访问失败页。"""
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{escape(message)}</title></head><body>"
        f"<p>{escape(message)}</p>"
        "</body></html>"
    )


def _url_without_token(request: Request) -> str:
    """分享或自检落地后去掉地址栏中的令牌，后续改走 Cookie。"""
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
    """转发给上游时去掉访问令牌，避免业务服务看到该参数。"""
    items = parse_qsl(request.url.query, keep_blank_values=True)
    if request.query_params.get("token"):
        items = [(key, value) for key, value in items if key != "token"]
    return urlencode(items)


def _app_port(name: str) -> int:
    """读取 Web 工程的本机端口。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is None:
            raise AppError(404, "服务不存在")
        return app.port
