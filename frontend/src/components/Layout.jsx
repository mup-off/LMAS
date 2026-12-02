import {
  Bell, BrainCircuit, Boxes, FileText, Gauge, ClipboardCheck, ClipboardList, Database, ExternalLink, Factory, History, LayoutDashboard,
  LogOut, Menu, Package, PackageCheck, Radio, ScanLine, Search, ShoppingCart, SlidersHorizontal, Sparkles, Truck, Users,
  Warehouse, X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, apiAll } from "../api";
import { PAGE_ROLES, ROLE_LABEL } from "../access";
import { useAuth } from "../auth";
import { connectLive, disconnectLive, onLiveEvent } from "../live";
import { cx } from "./ui";

// Menu items by section. `page` refers to PAGE_ROLES in access.js (the same rules as the route guards).
const NAV = [
  {
    section: "Overview",
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true, page: "dashboard" },
      { to: "/replenishment", label: "Replenishment", icon: Sparkles, page: "replenishment", badge: "replenishment" },
      { to: "/alerts", label: "Alerts", icon: Bell, page: "alerts", badge: "alerts" },
      { to: "/models", label: "AI models", icon: BrainCircuit, page: "models" },
    ],
  },
  {
    section: "Inbound",
    items: [
      { to: "/purchase-orders", label: "Purchase orders", icon: PackageCheck, page: "purchaseOrders", badge: "purchaseOrders" },
      { to: "/suppliers", label: "Suppliers", icon: Factory, page: "suppliers" },
    ],
  },
  {
    section: "Warehouse",
    items: [
      { to: "/inventory", label: "Inventory", icon: Boxes, page: "inventory" },
      { to: "/picking", label: "Picking & packing", icon: ClipboardList, page: "picking", badge: "picking" },
      { to: "/adjustments", label: "Adjustments", icon: ClipboardCheck, page: "adjustments", badge: "adjustments" },
      { to: "/locations", label: "Locations", icon: Warehouse, page: "locations" },
      { to: "/trace", label: "Lot trace", icon: ScanLine, page: "trace" },
    ],
  },
  {
    section: "Outbound",
    items: [
      { to: "/sales-orders", label: "Customer orders", icon: ShoppingCart, page: "salesOrders" },
      { to: "/shipments", label: "Shipments", icon: Truck, page: "shipments", badge: "shipments" },
    ],
  },
  {
    section: "Supplier portal",
    items: [
      { to: "/portal/orders", label: "Purchase orders", icon: FileText, page: "portalOrders", badge: "portal" },
      { to: "/portal/performance", label: "My performance", icon: Gauge, page: "portalPerformance" },
    ],
  },
  {
    section: "Administration",
    items: [
      { to: "/admin/products", label: "Products", icon: Package, page: "products" },
      { to: "/admin/users", label: "Users", icon: Users, page: "users" },
      { to: "/admin/settings", label: "System settings", icon: SlidersHorizontal, page: "settings" },
      { to: "/admin/audit", label: "Audit log", icon: History, page: "audit" },
      { href: `${window.location.protocol}//${window.location.hostname}:8000/admin/`, label: "Other master data",
        icon: Database, page: "users" },
    ],
  },
];

export default function Layout() {
  const { user, logout, can } = useAuth();
  const [open, setOpen] = useState(false);
  const [badges, setBadges] = useState({});
  const [liveTick, setLiveTick] = useState(0);
  const [toasts, setToasts] = useState([]);
  const location = useLocation();
  const isManager = can("MANAGER");

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    // To-do counts for the menu, per role (each call is one the role is allowed to make).
    const count = (key, path, params) => api(path, { params: { ...params, page_size: 1 } })
      .then((d) => setBadges((b) => ({ ...b, [key]: d.count }))).catch(() => {});
    setBadges({});
    if (isManager) {
      api("alerts/summary/").then((s) => setBadges((b) => ({ ...b, alerts: s.CRITICAL + s.WARNING }))).catch(() => {});
      count("adjustments", "inventory/adjustments/", { status: "PENDING" });
      count("replenishment", "replenishment/recommendations/", { status: "PROPOSED" });
    } else if (can("PROCUREMENT")) {
      count("replenishment", "replenishment/recommendations/", { status: "APPROVED" });
    }
    if (can("PROCUREMENT")) count("purchaseOrders", "inbound/purchase-orders/", { status: "DRAFT" });
    if (can("STOREKEEPER") && !isManager) {
      count("purchaseOrders", "inbound/purchase-orders/", { awaiting_inspection: "true" });
      Promise.all([
        api("outbound/pick-lists/", { params: { status: "OPEN", page_size: 1 } }),
        api("outbound/sales-orders/", { params: { status: "PICKED", page_size: 1 } }),
      ]).then(([a, b]) => setBadges((x) => ({ ...x, picking: a.count + b.count }))).catch(() => {});
    }
    if (can("DISPATCHER") && !isManager) count("shipments", "outbound/sales-orders/", { status: "PACKED" });
    if (user?.role === "SUPPLIER") count("portal", "portal/purchase-orders/", { supplier_status: "PENDING" });
  }, [location.pathname, isManager, can, liveTick]);

  // Live updates: one WebSocket while signed in; each stock movement refreshes badges and shows a toast.
  useEffect(() => {
    if (user?.role === "SUPPLIER") return undefined; // live stock updates are for company staff only
    connectLive();
    const off = onLiveEvent((ev) => {
      if (ev.type !== "stock.movement") return;
      setLiveTick((t) => t + 1);
      const toast = { id: `${ev.id}-${Date.now()}`, ...ev };
      setToasts((list) => [...list.slice(-2), toast]);
      setTimeout(() => setToasts((list) => list.filter((x) => x.id !== toast.id)), 5000);
    });
    return () => { off(); disconnectLive(); };
  }, [user?.role]);

  const initials = (user?.first_name?.[0] || user?.username?.[0] || "?").toUpperCase();

  return (
    <div className="min-h-screen md:grid md:grid-cols-[252px_minmax(0,1fr)]">
      {/* mobile top bar */}
      <div className="sticky top-0 z-30 flex items-center justify-between bg-chrome px-4 py-3 text-chrome-ink md:hidden">
        <Brand />
        <button onClick={() => setOpen(!open)} aria-label="Menu" className="rounded-xl p-1.5 hover:bg-chrome-ink/10">
          {open ? <X /> : <Menu />}
        </button>
      </div>

      <div className={cx("md:block", open ? "block" : "hidden")}>
        <aside className="dots relative flex flex-col overflow-hidden bg-chrome text-chrome-ink md:sticky md:top-3 md:m-3 md:h-[calc(100vh-24px)] md:rounded-[28px] md:shadow-lift">
          <div className="pointer-events-none absolute -top-24 -right-20 size-56 rounded-full bg-accent/25 blur-3xl" />
          <div className="relative hidden px-5 pt-6 pb-7 md:block"><Brand /></div>

          <div className="relative flex-1 overflow-y-auto">
            {NAV.map(({ section, items }) => ({ section, items: items.filter((i) => can(...PAGE_ROLES[i.page])) }))
              .filter(({ items }) => items.length).map(({ section, items }) => (
              <div key={section} className="mb-3">
                <div className="px-5 pb-2 text-[11px] font-semibold tracking-wider text-chrome-ink/40 uppercase">{section}</div>
                <nav className="flex flex-col gap-1 px-3">
                  {items.map((item) => (
                    <NavItem key={item.to || item.href} {...item} count={item.badge ? badges[item.badge] : 0} />
                  ))}
                </nav>
              </div>
            ))}
          </div>

          <div className="relative p-3">
            <div className="flex items-center gap-3 rounded-2xl bg-chrome-ink/8 p-3">
              <div className="grid size-10 place-items-center rounded-xl bg-accent font-display text-lg font-bold text-accent-ink">
                {initials}
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate font-semibold">{user?.first_name || user?.username}</div>
                <div className="truncate text-xs text-chrome-ink/55">{ROLE_LABEL[user?.role] || user?.role}{user?.supplier_name && ` · ${user.supplier_name}`}</div>
              </div>
              <button onClick={logout} title="Sign out"
                      className="rounded-xl p-2 text-chrome-ink/60 transition-colors hover:bg-chrome-ink/10 hover:text-chrome-ink">
                <LogOut className="size-4" />
              </button>
            </div>
          </div>
        </aside>
      </div>

      <div className="min-w-0">
        <TopBar alertCount={badges.alerts} showSearch={isManager} />
        <main className="mx-auto w-full max-w-[1400px] px-4 pt-2 pb-10 md:px-8">
          <Outlet />
        </main>
        <LiveToasts toasts={toasts} />
      </div>
    </div>
  );
}

const MOVE_VERB = { RECEIVE: "received", PUTAWAY: "put away", TRANSFER: "moved", PICK: "picked", DISPATCH: "dispatched", ADJUST: "adjusted" };

function LiveToasts({ toasts }) {
  return (
    <div className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-80 flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className="rise flex items-start gap-3 rounded-2xl bg-chrome p-3 text-sm text-chrome-ink shadow-lift">
          <Radio className="mt-0.5 size-4 shrink-0 animate-pulse text-accent" />
          <div className="min-w-0">
            <div><b className="font-mono">{t.quantity} × {t.product_sku}</b> {MOVE_VERB[t.movement_type] || t.movement_type.toLowerCase()}</div>
            <div className="truncate text-xs text-chrome-ink/60">
              {[t.from_location, t.to_location].filter(Boolean).join(" → ")} · {t.username}{t.reference && ` · ${t.reference}`}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

const navItemClass = "group flex items-center gap-3 rounded-2xl px-3 py-2.5 text-[15px] font-medium transition-all duration-200";
const navIdle = "text-chrome-ink/65 hover:translate-x-0.5 hover:bg-chrome-ink/8 hover:text-chrome-ink";

function NavItem({ to, href, label, icon: Icon, end, count }) {
  const inner = (
    <>
      <Icon className="size-[18px]" strokeWidth={2} />
      <span className="flex-1">{label}</span>
      {href && <ExternalLink className="size-3.5 opacity-50" />}
      {count > 0 && (
        <span className="grid min-w-5 place-items-center rounded-full bg-high px-1.5 text-[11px] font-bold text-white">
          {count}
        </span>
      )}
    </>
  );
  if (href) {
    return <a href={href} target="_blank" rel="noreferrer" className={cx(navItemClass, navIdle)}>{inner}</a>;
  }
  return (
    <NavLink to={to} end={end}
      className={({ isActive }) => cx(navItemClass, isActive
        ? "bg-accent text-accent-ink shadow-[0_10px_24px_-10px_var(--color-accent)]" : navIdle)}>
      {inner}
    </NavLink>
  );
}

function TopBar({ alertCount, showSearch }) {
  const today = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  return (
    <div className="mx-auto flex w-full max-w-[1400px] items-center gap-3 px-4 pt-5 pb-3 md:px-8">
      {showSearch && <QuickSearch />}
      <div className="ml-auto hidden text-sm font-medium text-muted lg:block">{today}</div>
      <Link to="/alerts" title="Alerts"
            className="relative grid size-10 place-items-center rounded-full bg-panel shadow-card ring-1 ring-line/60 transition-transform hover:scale-105">
        <Bell className="size-[18px]" />
        {alertCount > 0 && <span className="absolute top-2 right-2 size-2 rounded-full bg-high ring-2 ring-panel" />}
      </Link>
    </div>
  );
}

/** Product search: Ctrl+K (or /) to focus, arrows to move, Enter to open. */
function QuickSearch() {
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const [products, setProducts] = useState(null);
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    function onKey(e) {
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function load() {
    if (!products) apiAll("products/").then(setProducts).catch(() => setProducts([]));
  }

  const q = query.trim().toLowerCase();
  const matches = q && products
    ? products.filter((p) => p.sku.toLowerCase().includes(q) || p.name.toLowerCase().includes(q)
                          || p.category.toLowerCase().includes(q)).slice(0, 7)
    : [];

  function go(p) {
    setQuery("");
    inputRef.current?.blur();
    navigate(`/products/${p.id}`);
  }

  return (
    <div className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
      <input
        ref={inputRef}
        value={query}
        onChange={(e) => { setQuery(e.target.value); setIndex(0); }}
        onFocus={() => { setFocused(true); load(); }}
        onBlur={() => setTimeout(() => setFocused(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setIndex((i) => Math.min(i + 1, matches.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setIndex((i) => Math.max(i - 1, 0)); }
          if (e.key === "Enter" && matches[index]) go(matches[index]);
          if (e.key === "Escape") inputRef.current?.blur();
        }}
        placeholder="Search products by SKU, name or category"
        className="w-full rounded-full bg-panel py-2.5 pr-16 pl-11 text-sm shadow-card ring-1 ring-line/60 outline-none transition-all placeholder:text-muted focus:ring-4 focus:ring-accent/20"
      />
      <kbd className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 rounded-md bg-field px-1.5 py-0.5 font-mono text-[10px] text-muted ring-1 ring-line">
        Ctrl K
      </kbd>
      {focused && q && (
        <div className="absolute top-full right-0 left-0 z-40 mt-2 overflow-hidden rounded-2xl bg-panel p-1.5 shadow-lift ring-1 ring-line/60">
          {!products && <div className="px-3 py-2 text-sm text-muted">Loading…</div>}
          {products && !matches.length && <div className="px-3 py-2 text-sm text-muted">No product matches “{query}”.</div>}
          {matches.map((p, i) => (
            <button key={p.id} onMouseDown={() => go(p)} onMouseEnter={() => setIndex(i)}
                    className={cx("flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm",
                                  i === index ? "bg-accent-soft" : "")}>
              <span className="font-mono text-xs font-semibold text-accent">{p.sku}</span>
              <span className="flex-1 truncate">{p.name}</span>
              <span className="text-xs text-muted">{p.category}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-3">
      <div className="relative grid size-10 place-items-center rounded-2xl bg-accent shadow-[0_8px_20px_-6px_var(--color-accent)]">
        <span className="size-4 rounded-full border-[3px] border-accent-ink" />
      </div>
      <div>
        <div className="font-display text-xl leading-none font-bold tracking-tight">LMAS</div>
        <div className="mt-0.5 text-[11px] text-chrome-ink/50">Inventory intelligence</div>
      </div>
    </div>
  );
}
