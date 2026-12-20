"""接口请求和响应模型。"""

from datetime import datetime

from pydantic import BaseModel, Field


class Result(BaseModel):
    """统一响应。code 为 0 表示成功。"""

    code: int = 0
    message: str = "ok"
    data: object | None = None


class LoginRequest(BaseModel):
    """登录请求。"""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserView(BaseModel):
    """当前登录用户。"""

    username: str
    role: str = "user"


class UserCreate(BaseModel):
    """新增登录账号。"""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="user", min_length=1, max_length=16)


class PasswordUpdate(BaseModel):
    """重置管理员口令。"""

    password: str = Field(min_length=8, max_length=128)


class EntryView(BaseModel):
    """一个可访问页面。"""

    name: str
    url: str


class SiteView(BaseModel):
    """项目列表项。"""

    id: int
    name: str
    root_path: str
    server_name: str
    source: str
    public_url: str
    description: str = ""
    kind: str = "static"
    runtime: str = ""
    status: str = ""
    entries: list["EntryView"] = Field(default_factory=list)
    file_count: int
    model_count: int
    total_bytes: int
    scanned_at: datetime | None
    published_at: datetime | None = None


class AssetView(BaseModel):
    """文件列表项。"""

    id: int
    rel_path: str
    file_name: str
    extension: str
    is_model: int
    size_bytes: int
    modified_at: datetime


class AssetPage(BaseModel):
    """文件分页。"""

    total: int
    page: int
    page_size: int
    records: list[AssetView]


class ScanResult(BaseModel):
    """一次扫描的站点数。"""

    site_count: int


class UploadResult(BaseModel):
    """上传后的相对路径。"""

    rel_path: str


class AccessIssue(BaseModel):
    """签发静态项目或 Web 服务访问令牌。"""

    path: str = Field(min_length=1, max_length=1024)
    ttl_seconds: int | None = Field(default=None, ge=60, le=604800, description="分享有效期秒数，空则用默认两小时")
    framed: bool = Field(default=True, description="门户内部打开为真，分享签发为假")


class JsonFileUpdate(BaseModel):
    """覆盖写入项目 JSON 文件。"""

    project_name: str = Field(min_length=1, max_length=64)
    path: str = Field(min_length=1, max_length=512)
    content: str = Field(min_length=1)
