import {
  Boxes,
  Database,
  Gauge,
  ListTodo,
  Settings,
  Wrench,
} from "lucide-react";

export type PageId = "overview" | "datasets" | "jobs" | "tools" | "settings";

const NAVIGATION = [
  { id: "overview" as const, label: "概览", icon: Gauge },
  { id: "datasets" as const, label: "数据集", icon: Database },
  { id: "jobs" as const, label: "任务", icon: ListTodo },
  { id: "tools" as const, label: "工具", icon: Wrench },
];

interface SidebarProps {
  page: PageId;
  onChange: (page: PageId) => void;
}

export function Sidebar({ page, onChange }: SidebarProps) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark"><Boxes size={23} strokeWidth={2.2} /></span>
        <span>Vision Workbench</span>
      </div>
      <nav className="primary-nav" aria-label="主要导航">
        {NAVIGATION.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              className={page === item.id ? "nav-item active" : "nav-item"}
              onClick={() => onChange(item.id)}
              type="button"
            >
              <Icon size={20} strokeWidth={1.8} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>
      <button
        className={page === "settings" ? "nav-item settings-link active" : "nav-item settings-link"}
        onClick={() => onChange("settings")}
        type="button"
      >
        <Settings size={20} strokeWidth={1.8} />
        <span>设置</span>
      </button>
    </aside>
  );
}
