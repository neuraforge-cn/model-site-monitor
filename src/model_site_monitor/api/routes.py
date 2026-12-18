"""HTTP 接口。只做参数、登录校验和响应封装。"""

from pathlib import Path

from fastapi import APIRouter, File, Form, Query, Request, UploadFile

from model_site_monitor.api.schemas import (
    AssetPage,
    AssetView,
    LoginRequest,
    Result,
    ScanResult,
    SiteView,
    UploadResult,
    UserView,
)
from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.deploy import delete_project, deploy_project
from model_site_monitor.core.service import (
    AppError,
    authenticate,
    delete_asset,
    get_site,
    list_site_assets,
    list_sites,
    run_scan,
    save_upload,
)
from model_site_monitor.db.models import ModelAsset, Site

router = APIRouter(prefix="/api")


def ok(data: object | None = None, message: str = "ok") -> Result:
    """包装成功响应。"""
    return Result(code=0, message=message, data=data)


def require_user(request: Request) -> str:
    """从会话取出登录账号。未登录时抛出 AppError。"""
    username = request.session.get("username")
    if not username:
        raise AppError(401, "请先登录")
    return str(username)


@router.post("/login", response_model=Result)
def login(body: LoginRequest, request: Request) -> Result:
    """校验口令并写入会话。"""
    # 失败不区分账号不存在和口令错误
    if not authenticate(body.username, body.password):
        raise AppError(401, "账号或口令错误")
    request.session["username"] = body.username
    return ok(UserView(username=body.username).model_dump())


@router.post("/logout", response_model=Result)
def logout(request: Request) -> Result:
    """清除登录会话。"""
    request.session.clear()
    return ok()


@router.get("/me", response_model=Result)
def me(request: Request) -> Result:
    """返回当前登录账号。"""
    username = require_user(request)
    return ok(UserView(username=username).model_dump())


@router.post("/scan", response_model=Result)
def scan(request: Request) -> Result:
    """立即扫描 Nginx 静态目录。"""
    require_user(request)
    site_count = run_scan()
    return ok(ScanResult(site_count=site_count).model_dump())


@router.get("/sites", response_model=Result)
def sites(request: Request) -> Result:
    """列出已扫描到的网站。"""
    require_user(request)
    payload = [_site_view(item).model_dump() for item in list_sites()]
    return ok(payload)


@router.get("/sites/{site_id}", response_model=Result)
def site_detail(site_id: int, request: Request) -> Result:
    """查看一个网站的汇总信息。"""
    require_user(request)
    return ok(_site_view(get_site(site_id)).model_dump())


@router.get("/sites/{site_id}/assets", response_model=Result)
def site_assets(
    site_id: int,
    request: Request,
    keyword: str = "",
    model_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> Result:
    """分页列出网站目录中的文件。"""
    require_user(request)
    total, rows = list_site_assets(site_id, keyword, model_only, page, page_size)
    page_data = AssetPage(
        total=total,
        page=page,
        page_size=page_size,
        records=[_asset_view(item) for item in rows],
    )
    return ok(page_data.model_dump())


@router.post("/projects", response_model=Result)
def deploy(request: Request, project_name: str = Form(...), overwrite: bool = Form(False), file: UploadFile = File(...)) -> Result:
    """上传 zip，部署为静态根目录下的一个项目。"""
    require_user(request)
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise AppError(400, "请上传 zip 压缩包")
    settings = get_settings()
    temp_dir = Path(settings.data_dir) / "upload"
    temp_dir.mkdir(parents=True, exist_ok=True)
    package_path = temp_dir / "project.zip"
    written = 0
    try:
        with package_path.open("wb") as handle:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > settings.upload_max_bytes:
                    raise AppError(400, "压缩包超过大小限制")
                handle.write(chunk)
        name = deploy_project(project_name, package_path, overwrite)
    finally:
        package_path.unlink(missing_ok=True)
    return ok({"name": name, "public_url": _public_url(name)})


@router.delete("/projects/{site_id}", response_model=Result)
def remove_project(site_id: int, request: Request) -> Result:
    """删除整个项目目录。"""
    require_user(request)
    delete_project(site_id)
    return ok()


@router.post("/sites/{site_id}/assets", response_model=Result)
def upload_asset(site_id: int, request: Request, file: UploadFile = File(...)) -> Result:
    """上传一个模型文件到该网站的 models 目录。"""
    require_user(request)
    if not file.filename:
        raise AppError(400, "请选择文件")
    # 按 1MB 读取，避免把整个模型一次性放进内存
    rel_path = save_upload(site_id, file.filename, iter(lambda: file.file.read(1024 * 1024), b""))
    return ok(UploadResult(rel_path=rel_path).model_dump())


@router.delete("/sites/{site_id}/assets", response_model=Result)
def remove_asset(site_id: int, request: Request, rel_path: str = Query(min_length=1)) -> Result:
    """删除网站目录中的一个文件。"""
    require_user(request)
    delete_asset(site_id, rel_path)
    return ok()


def _site_view(site: Site) -> SiteView:
    """把站点行转成响应模型。"""
    return SiteView(
        id=site.id,
        name=site.name,
        root_path=site.root_path,
        server_name=site.server_name,
        source=site.source,
        file_count=site.file_count,
        model_count=site.model_count,
        total_bytes=site.total_bytes,
        public_url=_public_url(site.name),
        scanned_at=site.scanned_at,
    )


def _public_url(name: str) -> str:
    """拼出项目访问地址。"""
    base = get_settings().project_public_base.rstrip("/")
    return f"{base}/{name}/"


def _asset_view(asset: ModelAsset) -> AssetView:
    """把文件行转成响应模型。"""
    return AssetView(
        id=asset.id,
        rel_path=asset.rel_path,
        file_name=asset.file_name,
        extension=asset.extension,
        is_model=asset.is_model,
        size_bytes=asset.size_bytes,
        modified_at=asset.modified_at,
    )
