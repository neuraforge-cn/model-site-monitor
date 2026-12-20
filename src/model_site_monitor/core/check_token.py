"""开发自检用的固定令牌。配置为空时关闭。"""

import hmac

from fastapi import Request

from model_site_monitor.config.settings import get_settings

CHECK_COOKIE = "msm_check"
CHECK_HEADER = "x-service-token"
_CHECK_COOKIE_MAX_AGE = 86400


def configured_check_token() -> str:
    """返回已配置的自检令牌。未配置时返回空字符串。"""
    return get_settings().service_check_token.strip()


def request_check_token(request: Request) -> str:
    """从请求头、查询参数或 Cookie 读取自检令牌。"""
    header = (request.headers.get(CHECK_HEADER) or "").strip()
    if header:
        return header
    authorization = (request.headers.get("authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
        if bearer:
            return bearer
    query = (request.query_params.get("token") or "").strip()
    if query:
        return query
    return (request.cookies.get(CHECK_COOKIE) or "").strip()


def has_service_check(request: Request) -> bool:
    """当前请求是否带了有效的自检令牌。"""
    expected = configured_check_token()
    got = request_check_token(request)
    if not expected or not got:
        return False
    return hmac.compare_digest(expected, got)


def query_has_check_token(request: Request) -> bool:
    """地址栏里的 token 是否就是自检令牌。"""
    expected = configured_check_token()
    query = (request.query_params.get("token") or "").strip()
    if not expected or not query:
        return False
    return hmac.compare_digest(expected, query)


def apply_check_cookie(response) -> None:
    """写入自检 Cookie，后续静态资源请求不用再带查询参数。"""
    token = configured_check_token()
    if not token:
        return
    response.set_cookie(
        CHECK_COOKIE,
        token,
        max_age=_CHECK_COOKIE_MAX_AGE,
        path="/",
        httponly=True,
        samesite="lax",
    )
