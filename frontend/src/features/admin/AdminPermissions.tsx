import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Search, ShieldCheck } from "lucide-react";
import { apiGet, apiGetOptions, apiPatch, ApiError } from "../../shared/api";
import { Badge } from "../../shared/ui/Badge";
import { Note } from "../../shared/ui/Note";
import type { components } from "../../shared/types/api";

type AdminUser = components["schemas"]["AdminUserView"];
type UserPermissions = components["schemas"]["UserPermissionsView"];
type PermissionItem = components["schemas"]["UserPermissionItemView"];

const roleLabels = {
  superadmin: "超级管理员",
  admin: "管理员",
  regular: "普通用户",
} as const;

function GroupCheckbox({
  items,
  disabled,
  onToggle,
}: {
  items: PermissionItem[];
  disabled: boolean;
  onToggle: (granted: boolean) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const granted = items.filter((item) => item.granted).length;
  const all = items.length > 0 && granted === items.length;
  const partial = granted > 0 && !all;
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = partial;
  }, [partial]);
  return (
    <input
      ref={ref}
      type="checkbox"
      checked={all}
      disabled={disabled}
      aria-label={all ? "取消整组权限" : "勾选整组权限"}
      title={all ? "取消整组权限" : "勾选整组权限"}
      onChange={() => onToggle(!all)}
    />
  );
}

export function AdminPermissions({ notify }: { notify: (message: string) => void }) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<UserPermissions | null>(null);
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [busyKey, setBusyKey] = useState("");
  const [message, setMessage] = useState("正在读取用户…");

  useEffect(() => {
    const controller = new AbortController();
    // 用户选择器需要覆盖全部普通用户，分页拉取而不是只取首屏 100 条。
    apiGetOptions<AdminUser[]>("/admin/users", controller.signal)
      .then((page) => {
        if (controller.signal.aborted) return;
        const regular = page.data.filter((user) => user.role === "regular");
        setUsers(regular);
        setSelected((current) => current || regular[0]?.id || "");
        setMessage(regular.length ? "" : "暂无普通用户可配置权限。");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setMessage(error instanceof ApiError ? `用户列表读取失败：${error.message}` : "用户列表读取失败，请重试。");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    const controller = new AbortController();
    setDetail(null);
    setMessage("正在读取权限…");
    apiGet<UserPermissions>(`/admin/users/${selected}/permissions`, controller.signal)
      .then((value) => {
        if (controller.signal.aborted) return;
        setDetail(value);
        setMessage("");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setMessage(error instanceof ApiError ? `权限读取失败：${error.message}` : "权限读取失败，请重试。");
      });
    return () => controller.abort();
  }, [selected]);

  const save = async (grants: Record<string, boolean>, okMessage: string) => {
    if (!detail?.editable || busyKey) return;
    const previous = detail;
    setBusyKey(Object.keys(grants).join(","));
    setDetail({
      ...detail,
      items: detail.items.map((item) =>
        item.key in grants ? { ...item, granted: grants[item.key] } : item,
      ),
    });
    try {
      setDetail(await apiPatch<UserPermissions>(`/admin/users/${detail.user_id}/permissions`, { grants }));
      notify(okMessage);
    } catch (error: unknown) {
      setDetail(previous);
      notify(error instanceof ApiError ? error.message : "权限保存失败，请重试。");
    } finally {
      setBusyKey("");
    }
  };

  const groups = useMemo(() => {
    if (!detail) return [];
    const keyword = query.trim().toLowerCase();
    const grouped = new Map<string, PermissionItem[]>();
    for (const item of detail.items) {
      if (keyword && !`${item.label} ${item.api_label}`.toLowerCase().includes(keyword)) continue;
      grouped.set(item.group, [...(grouped.get(item.group) ?? []), item]);
    }
    return [...grouped.entries()];
  }, [detail, query]);

  const selectedUser = users.find((user) => user.id === selected);

  return (
    <div className="stack admin-permissions">
      <div className="admin-toolbar">
        <label className="permission-user-picker">
          <span>配置用户</span>
          <select value={selected} onChange={(event) => setSelected(event.target.value)} aria-label="选择要配置权限的普通用户">
            {users.length === 0 && <option value="">暂无普通用户</option>}
            {users.map((user) => (
              <option key={user.id} value={user.id}>
                {user.display_name}（@{user.login}）
              </option>
            ))}
          </select>
        </label>
        <div className="permission-search">
          <Search size={15} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="按页面名称或 API 名称搜索"
            aria-label="搜索页面或 API"
          />
        </div>
        {selectedUser && (
          <Badge tone={detail?.editable ? "green" : "orange"}>
            {roleLabels[selectedUser.role]}
            {detail?.editable ? "" : " · 不受功能权限限制"}
          </Badge>
        )}
      </div>

      {message && <p role="status" className="empty">{message}</p>}

      {detail && (
        <div className="permission-table-wrap">
          <table className="permission-table">
            <thead>
              <tr>
                <th className="permission-check" aria-label="勾选" />
                <th>页面名称</th>
                <th>API 名称</th>
                <th>推荐开启</th>
                <th>当前状态</th>
              </tr>
            </thead>
            <tbody>
              {groups.map(([group, items]) => {
                const isCollapsed = collapsed[group] ?? false;
                // 整组开关按该组全部条目计算，搜索只收敛展示行，避免出现“整组已开通”的误判。
                const groupItems = detail.items.filter((item) => item.group === group);
                return [
                  <tr key={`group-${group}`} className="permission-group-row">
                    <td className="permission-check">
                      <GroupCheckbox
                        items={groupItems}
                        disabled={!detail.editable || Boolean(busyKey)}
                        onToggle={(granted) =>
                          save(
                            Object.fromEntries(groupItems.map((item) => [item.key, granted])),
                            granted ? `已开通「${group}」全部权限` : `已关闭「${group}」全部权限`,
                          )
                        }
                      />
                    </td>
                    <td colSpan={4}>
                      <button
                        type="button"
                        className="permission-group-toggle"
                        aria-expanded={!isCollapsed}
                        onClick={() => setCollapsed((value) => ({ ...value, [group]: !isCollapsed }))}
                      >
                        {isCollapsed ? <ChevronRight size={15} /> : <ChevronDown size={15} />}
                        <b>{group}</b>
                        <small>
                          {groupItems.filter((item) => item.granted).length}/{groupItems.length}
                        </small>
                      </button>
                    </td>
                  </tr>,
                  ...(isCollapsed
                    ? []
                    : items.map((item) => (
                        <tr key={item.key} className={item.granted ? "" : "permission-row-off"}>
                          <td className="permission-check">
                            <input
                              type="checkbox"
                              checked={item.granted}
                              disabled={!detail.editable || Boolean(busyKey)}
                              aria-label={`${item.label}权限`}
                              onChange={() =>
                                save(
                                  { [item.key]: !item.granted },
                                  item.granted ? `已关闭「${item.label}」` : `已开通「${item.label}」`,
                                )
                              }
                            />
                          </td>
                          <td>
                            <b>{item.label}</b>
                            <small className="permission-hint">{item.description}</small>
                          </td>
                          <td className="permission-api">{item.api_label}</td>
                          <td>
                            <Badge tone={item.default_granted ? "green" : "neutral"}>
                              {item.default_granted ? "默认开启" : "默认关闭"}
                            </Badge>
                          </td>
                          <td className="permission-state">{item.granted ? "已授权" : "未授权"}</td>
                        </tr>
                      ))),
                ];
              })}
            </tbody>
          </table>
        </div>
      )}

      <Note>
        <ShieldCheck size={17} />
        勾选与取消即时生效：普通用户下一次请求就会按新权限校验，缺少权限的页面与按钮会被隐藏或禁用。新增页面默认无权限；管理员与超级管理员始终拥有全部功能。
      </Note>
    </div>
  );
}