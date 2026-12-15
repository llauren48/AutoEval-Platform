"""OAuth 会话与管理接口的公开响应。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class AuthResponse[T](BaseModel):
    data: T


class ProviderOption(BaseModel):
    provider: str
    display_name: str


class PasswordLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    password: SecretStr = Field(min_length=1, max_length=128)


class CreatePasswordUser(PasswordLogin):
    password: SecretStr = Field(min_length=12, max_length=128)


class UserView(BaseModel):
    id: str
    provider: str
    login: str
    display_name: str
    email: str | None
    avatar_url: str | None
    role: Literal["superadmin", "admin", "regular"]


class CurrentUserView(UserView):
    # 普通用户的功能权限键；管理员为全部键（便于前端统一判断）
    permissions: list[str]


class AdminUserView(UserView):
    suspended_at: str | None
    created_at: str | None


class PermissionSpecView(BaseModel):
    key: str
    label: str
    group: str
    api_label: str
    default_granted: bool
    description: str


class PermissionCatalogView(BaseModel):
    items: list[PermissionSpecView]


class UserPermissionItemView(PermissionSpecView):
    granted: bool


class UserPermissionsView(BaseModel):
    user_id: str
    login: str
    display_name: str
    role: Literal["superadmin", "admin", "regular"]
    # 管理员与超级管理员不受功能权限限制，前端据此隐藏勾选框
    editable: bool
    items: list[UserPermissionItemView]


class AdminConfigView(BaseModel):
    enforce_task_budget: bool
    evaluation_follow_up_enabled: bool
    langfuse_browser_url: str | None
    langfuse_host: str | None
    langfuse_project_id: str | None
    billing_execution_config: str | None


class LogoutResult(BaseModel):
    ok: bool
