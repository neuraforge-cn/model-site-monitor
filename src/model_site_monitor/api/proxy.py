"""把 /p/ 反代到项目目录，并校验访问令牌。"""

from html import escape
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from model_site_monitor.core.access import (
    apply_access_cookie,
    apply_standalone_cookie,
    cookie_name,
    request_token,
    resolve_project_file,
    token_project,
)
from model_site_monitor.core.check_token import apply_check_cookie, has_service_check, query_has_check_token
from model_site_monitor.core.service import AppError, require_site_open

router = APIRouter()

_NO_CACHE = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


@router.api_route("/p/{project}", methods=["GET", "HEAD"])
@router.api_route("/p/{project}/{path:path}", methods=["GET", "HEAD"])
def proxy_project(project: str, request: Request, path: str = "") -> Response:
    """校验令牌后直接返回项目文件。/p/ 是独立访问，内部跳转不再套监测站外壳。"""
    if not path and not request.url.path.endswith("/"):
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"/p/{project}/{query}", status_code=302)
    query_token = request.query_params.get("token", "")
    if has_service_check(request):
        try:
            require_site_open(project)
            target = resolve_project_file(project, path)
        except AppError as exc:
            return HTMLResponse(_error_page(exc.message), status_code=exc.status_code, headers=_NO_CACHE)
        if query_has_check_token(request):
            response = RedirectResponse(url=_url_without_token(request), status_code=302, headers=_NO_CACHE)
            apply_check_cookie(response)
            return response
        response = FileResponse(target, headers=_NO_CACHE)
        apply_check_cookie(response)
        return response
    token = request_token(query_token, request.cookies.get(cookie_name(project), ""))
    try:
        token_name = token_project(token)
        if token_name != project:
            raise AppError(401, "分享链接无效")
        require_site_open(project)
        target = resolve_project_file(project, path)
    except AppError as exc:
        return HTMLResponse(_error_page(exc.message), status_code=exc.status_code, headers=_NO_CACHE)
    if query_token:
        response = RedirectResponse(url=_url_without_token(request), status_code=302, headers=_NO_CACHE)
        apply_access_cookie(response, project, token)
        apply_standalone_cookie(response, project, token, enabled=True)
        return response
    response = FileResponse(target, headers=_NO_CACHE)
    apply_access_cookie(response, project, token)
    return response


def _url_without_token(request: Request) -> str:
    """分享链接落地后去掉地址栏中的令牌，后续改走 Cookie。"""
    query = [(key, value) for key, value in parse_qsl(request.url.query, keep_blank_values=True) if key != "token"]
    if not query:
        return request.url.path
    return f"{request.url.path}?{urlencode(query)}"


def _error_page(message: str) -> str:
    """生成简单的访问失败页。"""
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{escape(message)}</title></head><body>"
        f"<p>{escape(message)}</p>"
        "</body></html>"
    )
