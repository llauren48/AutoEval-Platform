import { createContext, useContext } from "react";

// 与后端 identity/permissions.py 的权限目录保持一致；新增页面或写操作时同步登记。
export type PermissionKey =
  | "page.home"
  | "page.console"
  | "page.config"
  | "page.tasks"
  | "page.reports"
  | "page.leaderboard"
  | "action.evaluation.submit"
  | "action.config.manage"
  | "action.resources.ssh.manage";

export const PAGE_PERMISSIONS: Record<string, PermissionKey> = {
  home: "page.home",
  console: "page.console",
  "console/performance": "page.console",
  config: "page.config",
  tasks: "page.tasks",
  reports: "page.reports",
  leaderboard: "page.leaderboard",
};

export const PERMISSION_LABELS: Record<PermissionKey, string> = {
  "page.home": "首页",
  "page.console": "控制台",
  "page.config": "测评配置",
  "page.tasks": "任务管理",
  "page.reports": "报告管理",
  "page.leaderboard": "测评榜单",
  "action.evaluation.submit": "发起、续跑与重试测评",
  "action.config.manage": "维护测评配置",
  "action.resources.ssh.manage": "维护 SSH 节点",
};

export type PermissionState = {
  can: (key: PermissionKey) => boolean;
  isAdmin: boolean;
};

// 按钮禁用时的统一说明，与后端 403 文案保持一致
export function deniedHint(key: PermissionKey): string {
  return `缺少「${PERMISSION_LABELS[key]}」权限，请联系管理员开通`;
}

// 默认拒绝：缺少 Provider 时宁可隐藏/禁用入口，也不误放行；后端仍会校验。
export const PermissionContext = createContext<PermissionState>({
  can: () => false,
  isAdmin: false,
});

export function usePermissions(): PermissionState {
  return useContext(PermissionContext);
}

// 页面 hash 归属哪个页面权限（详情页沿用量表页权限）
export function requiredPermission(page: string): PermissionKey | null {
  if (page === "home") return "page.home";
  if (page === "console" || page === "console/performance") return "page.console";
  if (page === "config" || page.startsWith("config/")) return "page.config";
  if (page === "tasks" || page.startsWith("run/") || page.startsWith("evaluate?")) return "page.tasks";
  if (page === "reports" || page.startsWith("report/")) return "page.reports";
  if (page === "leaderboard") return "page.leaderboard";
  // 管理员页面与数据工作台由角色裁决，不走功能权限
  return null;
}