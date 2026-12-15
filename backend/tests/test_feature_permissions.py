"""功能权限：目录默认值、请求映射与管理员授权接口。"""

import uuid as uuid_lib
from datetime import UTC, datetime, timedelta

import httpx

from autoeval.entrypoints.api import create_app
from autoeval.identity.guards import Principal
from autoeval.identity.models import PlatformUser, UserSession
from autoeval.identity.permissions import (
    DEFAULT_GRANTS,
    effective_permissions,
    permission_for_request,
)
from autoeval.infrastructure.config import Settings
from autoeval.infrastructure.db import create_database


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def _make_app(settings: Settings):
    app = create_app(settings)
    engine, sessions = create_database(settings)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = sessions
    return app


def test_catalog_defaults_keep_existing_capabilities():
    """存量权限默认开启，新增页面才需要管理员主动勾选。"""
    assert DEFAULT_GRANTS["page.console"] is True
    assert DEFAULT_GRANTS["action.evaluation.submit"] is True


def test_effective_permissions_applies_overrides_and_ignores_unknown_keys():
    assert effective_permissions("regular") == set(DEFAULT_GRANTS)
    reduced = effective_permissions(
        "regular", {"page.reports": False, "action.resources.ssh.manage": False}
    )
    assert "page.reports" not in reduced
    assert "action.resources.ssh.manage" not in reduced
    assert "page.tasks" in reduced
    # 目录外的历史键不参与计算
    assert effective_permissions("regular", {"legacy.key": False}) == set(DEFAULT_GRANTS)
    # 管理员始终拥有全部权限
    assert effective_permissions("admin", {"page.reports": False}) == set(DEFAULT_GRANTS)


def test_permission_for_request_maps_read_and_write():
    runs = permission_for_request("GET", "/api/autoeval/v1/runs")
    # 首页不直接读任务接口，任务数据只由任务页权限放行
    assert runs is not None and "page.tasks" in runs and "page.home" not in runs
    submit = permission_for_request("POST", "/api/autoeval/v1/runs")
    assert submit == {"action.evaluation.submit"}
    retry = permission_for_request("POST", "/api/autoeval/v1/evaluation-tasks/abc/cases/x/retry")
    assert retry == {"action.evaluation.submit"}
    config_write = permission_for_request("PUT", "/api/autoeval/v1/test-configs/abc")
    assert config_write == {"action.config.manage"}
    config_read = permission_for_request("GET", "/api/autoeval/v1/test-configs")
    assert config_read is not None and {"page.console", "page.config"} <= config_read
    ssh_write = permission_for_request("POST", "/api/autoeval/v1/ssh-resources")
    assert ssh_write == {"action.resources.ssh.manage"}
    # 报告页专属的 badcase 证据按报告权限匹配
    badcase = permission_for_request("GET", "/api/autoeval/v1/runs/r1/badcase-comparison")
    assert badcase == {"page.reports"}
    # 任务页与报告页共用的样本历史，任一页面权限即可读取
    history = permission_for_request("GET", "/api/autoeval/v1/runs/r1/case-executions")
    assert history == {"page.reports", "page.tasks"}
    evidence = permission_for_request("GET", "/api/autoeval/v1/case-executions/c1/evidence")
    assert evidence == {"page.reports", "page.tasks"}
    # 统一输出证据与报告分析只服务报告页
    unified = permission_for_request("GET", "/api/autoeval/v1/runs/r1/unified-output")
    assert unified == {"page.reports"}
    analysis = permission_for_request("POST", "/api/autoeval/v1/reports/r1/analysis:start")
    assert analysis == {"page.reports"}
    # 管理员专属与诊断类接口不受功能权限管辖
    assert permission_for_request("GET", "/api/autoeval/v1/admin/users") is None


def test_principal_view_exposes_sorted_permissions():
    principal = Principal(
        id="u1",
        provider="github",
        login="member",
        display_name="Member",
        email=None,
        avatar_url=None,
        role="regular",
        permissions=frozenset({"page.tasks", "page.home"}),
    )
    assert principal.as_view()["permissions"] == ["page.home", "page.tasks"]


async def test_permission_revocation_applies_to_live_session(isolated_database_url):
    """管理员取消勾选后，普通用户同一会话的下一次请求立即被拒绝。"""
    app = _make_app(_settings(auth_mode="oauth", database_url=isolated_database_url))
    sessions = app.state.sessions
    admin, admin_session = await _make_user(sessions, "admin")
    member, member_session = await _make_user(sessions, "regular")
    prefix = "/api/autoeval/v1"
    transport = httpx.ASGITransport(app=app)
    try:
        async with (
            httpx.AsyncClient(
                transport=transport, base_url="http://test", cookies={"ae_session": str(admin_session)}
            ) as manager,
            httpx.AsyncClient(
                transport=transport, base_url="http://test", cookies={"ae_session": str(member_session)}
            ) as regular,
        ):
            catalog = await manager.get(f"{prefix}/admin/permissions/catalog")
            assert catalog.status_code == 200
            keys = [item["key"] for item in catalog.json()["data"]["items"]]
            assert "page.reports" in keys and "page.console" in keys

            detail = await manager.get(f"{prefix}/admin/users/{member.id}/permissions")
            assert detail.status_code == 200
            assert detail.json()["data"]["editable"] is True

            # 默认权限下报告页可读
            assert (await regular.get(f"{prefix}/reports")).status_code == 200

            revoked = await manager.patch(
                f"{prefix}/admin/users/{member.id}/permissions",
                json={"grants": {"page.reports": False}},
            )
            assert revoked.status_code == 200
            items = {item["key"]: item["granted"] for item in revoked.json()["data"]["items"]}
            assert items["page.reports"] is False

            # 未吊销的任务页仍可访问；报告页立刻 403
            assert (await regular.get(f"{prefix}/runs")).status_code == 200
            denied = await regular.get(f"{prefix}/reports")
            assert denied.status_code == 403
            assert "报告管理" in denied.json()["error"]["message"]

            me = await regular.get(f"{prefix}/auth/me")
            assert "page.reports" not in me.json()["data"]["permissions"]
    finally:
        await _cleanup_user(sessions, member.id)
        await _cleanup_user(sessions, admin.id)
        await app.state.engine.dispose()


async def test_permission_admin_boundaries(isolated_database_url):
    """管理员账号不可配置、普通用户不可调用管理接口、未知权限键 422。"""
    app = _make_app(_settings(auth_mode="oauth", database_url=isolated_database_url))
    sessions = app.state.sessions
    admin, admin_session = await _make_user(sessions, "admin")
    member, member_session = await _make_user(sessions, "regular")
    prefix = "/api/autoeval/v1"
    transport = httpx.ASGITransport(app=app)
    try:
        async with (
            httpx.AsyncClient(
                transport=transport, base_url="http://test", cookies={"ae_session": str(admin_session)}
            ) as manager,
            httpx.AsyncClient(
                transport=transport, base_url="http://test", cookies={"ae_session": str(member_session)}
            ) as regular,
        ):
            # 普通用户没有管理接口权限
            assert (await regular.get(f"{prefix}/admin/permissions/catalog")).status_code == 403

            # 管理员自身不受功能权限表约束
            own = await manager.patch(
                f"{prefix}/admin/users/{admin.id}/permissions",
                json={"grants": {"page.reports": False}},
            )
            assert own.status_code == 403

            unknown = await manager.patch(
                f"{prefix}/admin/users/{member.id}/permissions",
                json={"grants": {"unknown.key": False}},
            )
            assert unknown.status_code == 422
    finally:
        await _cleanup_user(sessions, member.id)
        await _cleanup_user(sessions, admin.id)
        await app.state.engine.dispose()


async def _make_user(sessions, role: str):
    session_id = uuid_lib.uuid4()
    async with sessions() as session:
        user = PlatformUser(
            provider="github",
            provider_uid=f"g-{uuid_lib.uuid4().hex[:10]}",
            login=f"u-{uuid_lib.uuid4().hex[:8]}",
            display_name="Permission Tester",
            role=role,
        )
        session.add(user)
        await session.flush()
        session.add(
            UserSession(
                id=session_id,
                user_id=user.id,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        await session.commit()
        return user, session_id


async def _cleanup_user(sessions, user_id):
    from sqlalchemy import delete

    from autoeval.identity.models import UserPermission

    async with sessions() as session:
        await session.execute(delete(UserPermission).where(UserPermission.user_id == user_id))
        await session.execute(delete(UserSession).where(UserSession.user_id == user_id))
        await session.execute(delete(PlatformUser).where(PlatformUser.id == user_id))
        await session.commit()