"""功能权限目录：普通用户的页面可见性与关键写操作授权。

权限分为两类：

- ``page.*``：页面可见性。失去权限时前端隐藏导航与页面内容，对应读接口返回 403。
- ``action.*``：关键写操作。页面可只读时仍需单独授权才能提交测评、维护配置或管理 SSH 节点。

目录是代码内的静态清单：新增页面或写操作必须在 ``PERMISSION_SPECS`` 登记，
否则普通用户无法获得该权限。存量项 ``default_granted=True`` 保证升级后普通用户
能力不变；新增项默认关闭，需要管理员在「权限管理」中主动勾选。

管理员与超级管理员不走本目录，仍由 ``require_admin`` / ``require_superadmin`` 裁决。
"""

import re
from dataclasses import dataclass

PAGE_GROUP = "页面访问"
ACTION_GROUP = "关键操作"

ADMIN_ROLES = frozenset({"admin", "superadmin"})

READ_METHODS = frozenset({"GET", "HEAD"})
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class PermissionSpec:
    key: str
    label: str
    group: str
    api_label: str
    default_granted: bool
    description: str


PERMISSION_SPECS: tuple[PermissionSpec, ...] = (
    PermissionSpec(
        key="page.home",
        label="首页",
        group=PAGE_GROUP,
        api_label="页面导航（最近记录随对应页面权限）",
        default_granted=True,
        description="首页的最近报告、最近任务与快速入口；两类最近记录分别随「报告管理」「任务管理」权限显示。",
    ),
    PermissionSpec(
        key="page.console",
        label="控制台",
        group=PAGE_GROUP,
        api_label="GET /models · /test-configs · /ssh-resources",
        default_granted=True,
        description="选择模型、数据集与执行资源，查看参数建议与耗时估算。",
    ),
    PermissionSpec(
        key="page.config",
        label="测评配置",
        group=PAGE_GROUP,
        api_label="GET /test-configs · /profiles · /dataset-manifests",
        default_granted=True,
        description="查看测试参数、样本清单、执行绑定与 SSH 资源池。",
    ),
    PermissionSpec(
        key="page.tasks",
        label="任务管理",
        group=PAGE_GROUP,
        api_label="GET /runs · /evaluation-tasks · /executor-files",
        default_granted=True,
        description="查看任务列表、轮次、日志与执行证据。",
    ),
    PermissionSpec(
        key="page.reports",
        label="报告管理",
        group=PAGE_GROUP,
        api_label="GET /reports · /case-executions · /badcase-comparison",
        default_granted=True,
        description="查看归档报告、样本执行历史、badcase 对比与报告分析。",
    ),
    PermissionSpec(
        key="page.leaderboard",
        label="测评榜单",
        group=PAGE_GROUP,
        api_label="GET /leaderboard",
        default_granted=True,
        description="按来源与比较条件查看已公布榜单。",
    ),
    PermissionSpec(
        key="action.evaluation.submit",
        label="发起、续跑与重试测评",
        group=ACTION_GROUP,
        api_label="POST /runs · /evaluation-tasks · /planning/probes",
        default_granted=True,
        description="提交测评、续跑、单 Case 重试、取消与清理任务。",
    ),
    PermissionSpec(
        key="action.config.manage",
        label="维护测评配置",
        group=ACTION_GROUP,
        api_label="POST/PUT /test-configs · /profiles · /dataset-manifests · /models",
        default_granted=True,
        description="新增或修改测试参数、样本清单、模型服务与执行绑定。",
    ),
    PermissionSpec(
        key="action.resources.ssh.manage",
        label="维护 SSH 节点",
        group=ACTION_GROUP,
        api_label="POST/PUT /ssh-resources",
        default_granted=True,
        description="登记、编辑 SSH 节点与凭据，连通性探测。",
    ),
)

PERMISSION_KEYS: frozenset[str] = frozenset(spec.key for spec in PERMISSION_SPECS)
DEFAULT_GRANTS: dict[str, bool] = {spec.key: spec.default_granted for spec in PERMISSION_SPECS}


def effective_permissions(role: str, overrides: dict[str, bool] | None = None) -> frozenset[str]:
    """按角色与逐用户覆盖项计算有效权限集合。

    管理员及以上视为拥有全部权限（便于前端统一展示）；普通用户取默认值，
    由 ``overrides`` 覆盖。目录外或历史遗留的 key 一律忽略。
    """
    if role in ADMIN_ROLES:
        return PERMISSION_KEYS
    overrides = overrides or {}
    return frozenset(
        key for key, default in DEFAULT_GRANTS.items() if overrides.get(key, default)
    )


@dataclass(frozen=True)
class RouteRule:
    """读/写接口到权限键的映射；``any_of`` 命中任一即可。"""

    pattern: re.Pattern[str]
    methods: frozenset[str]
    any_of: frozenset[str]


def _rule(
    pattern: str, methods: frozenset[str], *keys: str, exact: bool = False
) -> RouteRule:
    # 前缀规则只匹配路径边界，避免 /runs 误吞 /runs/... 之外的相似前缀
    regex = re.compile(pattern + (r"$" if exact else r"(?:/|$)"))
    return RouteRule(regex, methods, frozenset(keys))


_ROUTE_RULES: tuple[RouteRule, ...] = (
    # 任务页与报告页都会读取报告内嵌的样本历史与证据（路径挂在 /runs 之下，需先匹配）
    _rule(
        r"^/api/autoeval/v1/runs/[^/]+/(?:case-executions|result-revisions)",
        READ_METHODS,
        "page.reports",
        "page.tasks",
    ),
    # 报告页专属的 badcase 对比与统一输出证据
    _rule(
        r"^/api/autoeval/v1/runs/[^/]+/(?:badcase-comparison|badcase-case|badcase-export|"
        r"unified-output)",
        READ_METHODS | {"POST"},
        "page.reports",
    ),
    _rule(r"^/api/autoeval/v1/case-executions", READ_METHODS, "page.reports", "page.tasks"),
    # 写操作：提交测评、续跑、重试、取消与清理
    _rule(r"^/api/autoeval/v1/runs", WRITE_METHODS, "action.evaluation.submit"),
    _rule(r"^/api/autoeval/v1/evaluation-tasks", WRITE_METHODS, "action.evaluation.submit"),
    _rule(r"^/api/autoeval/v1/planning", WRITE_METHODS, "action.evaluation.submit"),
    # 写操作：报告分析（评审接口自身另有 require_admin 裁决）
    _rule(r"^/api/autoeval/v1/reports", WRITE_METHODS, "page.reports"),
    _rule(r"^/api/autoeval/v1/aisbench-monitored", WRITE_METHODS, "action.evaluation.submit"),
    # 写操作：SSH 节点管理
    _rule(r"^/api/autoeval/v1/ssh-resources", WRITE_METHODS, "action.resources.ssh.manage"),
    # 写操作：测评配置维护（含模型服务、凭据与执行绑定）
    _rule(
        r"^/api/autoeval/v1/(?:test-configs|profiles|dataset-manifests|models|targets|"
        r"target-bindings|credentials|resources|standard-inputs)",
        WRITE_METHODS,
        "action.config.manage",
    ),
    # 读操作：报告与榜单
    _rule(r"^/api/autoeval/v1/reports", READ_METHODS, "page.reports"),
    _rule(r"^/api/autoeval/v1/leaderboard", READ_METHODS, "page.leaderboard"),
    # 读操作：任务与执行证据（首页不直接读任务接口，最近任务卡片随本权限显示）
    _rule(r"^/api/autoeval/v1/runs", READ_METHODS, "page.tasks"),
    _rule(r"^/api/autoeval/v1/evaluation-tasks", READ_METHODS, "page.tasks"),
    _rule(r"^/api/autoeval/v1/executor-files", READ_METHODS, "page.tasks"),
    _rule(r"^/api/autoeval/v1/fixtures", READ_METHODS, "page.tasks"),
    # 读操作：控制台与配置共用同一组资源接口，任一页面权限即可读取
    _rule(r"^/api/autoeval/v1/planning", READ_METHODS, "page.console"),
    _rule(r"^/api/autoeval/v1/models", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/test-configs", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/profiles", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/dataset-manifests", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/target-bindings", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/resources", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/standard-inputs", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/ssh-resources", READ_METHODS, "page.console", "page.config"),
    _rule(r"^/api/autoeval/v1/aisbench-monitored", READ_METHODS, "page.console"),
)


def permission_for_request(method: str, path: str) -> frozenset[str] | None:
    """返回该请求要求的权限集合；``None`` 表示不在功能权限管辖范围。"""
    for rule in _ROUTE_RULES:
        if method.upper() in rule.methods and rule.pattern.match(path):
            return rule.any_of
    return None


def check_permission(role: str, permissions: frozenset[str], required: frozenset[str]) -> bool:
    """管理员直接放行；普通用户命中任一权限键即通过。"""
    if role in ADMIN_ROLES:
        return True
    return bool(permissions & required)


def permission_labels(keys: frozenset[str]) -> str:
    """用于 403 提示的权限名列表。"""
    labels = [spec.label for spec in PERMISSION_SPECS if spec.key in keys]
    return "或".join(labels) or "该功能"


def catalog_view() -> list[dict]:
    return [
        {
            "key": spec.key,
            "label": spec.label,
            "group": spec.group,
            "api_label": spec.api_label,
            "default_granted": spec.default_granted,
            "description": spec.description,
        }
        for spec in PERMISSION_SPECS
    ]