import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  FileText,
  LogOut,
  Menu,
  Package,
  Pin,
  Plus,
  Settings as SettingsIcon,
  SlidersHorizontal,
  TrendingUp,
  Users,
  X,
} from "lucide-react";
import { api, getStoredToken, setStoredToken } from "./api";
import { BillDetailModal } from "./components/BillDetailModal";
import { t } from "./i18n";
import { CustomersScreen } from "./screens/CustomersScreen";
import { EntryScreen } from "./screens/EntryScreen";
import { InventoryScreen } from "./screens/InventoryScreen";
import { MainChatScreen } from "./screens/MainChatScreen";
import { SalesScreen } from "./screens/SalesScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import type {
  AgentMode,
  AppTab,
  CommittedTransaction,
  SessionUser,
  Shop,
  UiLang,
} from "./types";

function formatBillDateLabel(isoString: string, lang: UiLang): string {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const diffDays = Math.round(
    (startOfToday.getTime() - startOfDate.getTime()) / (1000 * 60 * 60 * 24)
  );

  if (diffDays === 0) {
    const timeStr = date.toLocaleTimeString(lang === "hi" ? "hi-IN" : "en-US", {
      hour: "numeric",
      minute: "2-digit",
    });
    return lang === "hi" ? `आज, ${timeStr}` : `Today, ${timeStr}`;
  }
  if (diffDays === 1) {
    return lang === "hi" ? "कल" : "Yesterday";
  }
  return date.toLocaleDateString(lang === "hi" ? "hi-IN" : "en-US", {
    month: "short",
    day: "numeric",
  });
}

export function App() {
  const [uiLang, setUiLang] = useState<UiLang>(() => {
    try {
      return localStorage.getItem("kiranavoice_ui_lang") === "hi" ? "hi" : "en";
    } catch {
      return "en";
    }
  });
  const [shop, setShop] = useState<Shop | null>(null);
  const [user, setUser] = useState<SessionUser | null>(null);
  const [tab, setTab] = useState<AppTab>("chat");
  const [chatMode, setChatMode] = useState<AgentMode>("new_bill");
  const [newBillSignal, setNewBillSignal] = useState<number>(0);
  const [booting, setBooting] = useState<boolean>(true);

  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [recentBills, setRecentBills] = useState<CommittedTransaction[]>([]);
  const [pinnedBillIds, setPinnedBillIds] = useState<number[]>([]);
  const [selectedBill, setSelectedBill] = useState<CommittedTransaction | null>(null);

  const profileRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api
      .getMe()
      .then((res) => {
        setShop(res.shop);
        setUser(res.user);
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setBooting(false));
  }, []);

  const loadRecentBills = useCallback(() => {
    if (!shop) return;
    api
      .getTransactions()
      .then((r) => setRecentBills(r.transactions || []))
      .catch(() => {});
  }, [shop]);

  useEffect(() => {
    if (!shop) {
      setRecentBills([]);
      setPinnedBillIds([]);
      return;
    }
    try {
      const raw = localStorage.getItem(`kiranavoice_pinned_bills_${shop.id}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          setPinnedBillIds(parsed.filter((n) => typeof n === "number"));
        }
      }
    } catch {
      // ignore invalid storage
    }
    loadRecentBills();
  }, [shop, loadRecentBills]);

  useEffect(() => {
    const handleOutsideClick = (e: MouseEvent) => {
      if (profileRef.current && !profileRef.current.contains(e.target as Node)) {
        setProfileMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  const toggleUiLang = () =>
    setUiLang((prev) => {
      const next = prev === "en" ? "hi" : "en";
      try {
        localStorage.setItem("kiranavoice_ui_lang", next);
      } catch {
        // ignore storage errors
      }
      return next;
    });

  const togglePinBill = (billId: number) => {
    if (!shop) return;
    setPinnedBillIds((prev) => {
      const exists = prev.includes(billId);
      const next = exists ? prev.filter((id) => id !== billId) : [billId, ...prev];
      try {
        localStorage.setItem(`kiranavoice_pinned_bills_${shop.id}`, JSON.stringify(next));
      } catch {
        // ignore storage quota errors
      }
      return next;
    });
  };

  const orderedBills = useMemo(() => {
    const pinnedSet = new Set(pinnedBillIds);
    const pinned = recentBills.filter((b) => pinnedSet.has(b.id));
    const unpinned = recentBills.filter((b) => !pinnedSet.has(b.id));
    return [...pinned, ...unpinned].slice(0, 12);
  }, [recentBills, pinnedBillIds]);

  const handleStartNewBill = () => {
    setTab("chat");
    setChatMode("new_bill");
    setNewBillSignal((n) => n + 1);
    setSelectedBill(null);
    setMobileMenuOpen(false);
  };

  const handleLogout = () => {
    setStoredToken(null);
    setShop(null);
    setUser(null);
    setProfileMenuOpen(false);
    setMobileMenuOpen(false);
  };

  if (booting) {
    return (
      <div className="min-h-screen gemini-canvas-bg flex items-center justify-center text-sm font-medium text-[#5F6368]">
        Loading...
      </div>
    );
  }

  if (!shop || !user) {
    return (
      <EntryScreen
        uiLang={uiLang}
        onToggleUiLang={toggleUiLang}
        onAuth={(s, u) => {
          setShop(s);
          setUser(u);
        }}
      />
    );
  }

  const shopInitial = (shop.name || user.username || "S").trim().charAt(0).toUpperCase();

  const sidebarContent = (
    <div className="flex flex-col h-full bg-[#F0F4F9] text-[#1F2937] select-none">
      {/* Brand */}
      <div className="px-5 pt-5 pb-4 flex items-center justify-between">
        <button
          type="button"
          onClick={handleStartNewBill}
          className="flex items-center text-left group"
        >
          <span className="text-[19px] font-bold tracking-tight text-[#1F2937] group-hover:text-[#0B57D0] transition">
            {t(uiLang, "appTitle")}
          </span>
        </button>
        <button
          type="button"
          onClick={() => setMobileMenuOpen(false)}
          className="md:hidden p-1.5 rounded-full text-[#5F6368] hover:bg-[#E1E6EE]"
          aria-label={t(uiLang, "close")}
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Primary + New Bill Pill */}
      <div className="px-4 pb-4">
        <button
          type="button"
          onClick={handleStartNewBill}
          className={`w-full flex items-center gap-3 px-4 py-3 rounded-full text-sm font-semibold transition shadow-[0_1px_2px_rgba(15,23,42,0.04)] ${
            tab === "chat" && chatMode === "new_bill"
              ? "bg-[#D3E3FD] text-[#041E49]"
              : "bg-[#E2ECFC] hover:bg-[#D3E3FD] text-[#041E49]"
          }`}
        >
          <Plus className="w-4 h-4 stroke-[2.5]" />
          <span>{t(uiLang, "newBill")}</span>
        </button>
      </div>

      {/* Navigation Links */}
      <nav className="px-3 space-y-1">
        {(
          [
            {
              id: "manage" as const,
              label: t(uiLang, "tabManage"),
              Icon: SlidersHorizontal,
              active: tab === "chat" && chatMode === "manage",
              onClick: () => {
                setTab("chat");
                setChatMode("manage");
                setMobileMenuOpen(false);
              },
            },
            {
              id: "customers" as const,
              label: t(uiLang, "tabCustomers"),
              Icon: Users,
              active: tab === "customers",
              onClick: () => {
                setTab("customers");
                setMobileMenuOpen(false);
              },
            },
            {
              id: "inventory" as const,
              label: t(uiLang, "tabInventory"),
              Icon: Package,
              active: tab === "inventory",
              onClick: () => {
                setTab("inventory");
                setMobileMenuOpen(false);
              },
            },
            {
              id: "sales" as const,
              label: t(uiLang, "tabSales"),
              Icon: TrendingUp,
              active: tab === "sales",
              onClick: () => {
                setTab("sales");
                setMobileMenuOpen(false);
              },
            },
            {
              id: "settings" as const,
              label: t(uiLang, "tabSettings"),
              Icon: SettingsIcon,
              active: tab === "settings",
              onClick: () => {
                setTab("settings");
                setMobileMenuOpen(false);
              },
            },
          ] as const
        ).map(({ id, label, Icon, active, onClick }) => (
          <button
            key={id}
            type="button"
            onClick={onClick}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-full text-[13.5px] font-medium transition ${
              active
                ? "bg-[#D3E3FD]/80 text-[#041E49] font-semibold"
                : "text-[#3C4043] hover:bg-[#E3E8F0]"
            }`}
          >
            <Icon className={`w-4 h-4 ${active ? "text-[#0B57D0]" : "text-[#444746]"}`} />
            <span className="truncate">{label}</span>
          </button>
        ))}
      </nav>

      {/* Previous Bills Section */}
      <div className="mt-6 flex-1 min-h-0 flex flex-col px-3 pb-4">
        <div className="px-3 pb-2 text-[11px] font-semibold tracking-wider text-[#5F6368] uppercase">
          {t(uiLang, "previousBills")}
        </div>
        <div className="flex-1 overflow-y-auto space-y-1 pr-0.5">
          {orderedBills.length === 0 ? (
            <p className="px-3 py-2 text-xs text-[#747775]">{t(uiLang, "noPreviousBills")}</p>
          ) : (
            orderedBills.map((bill) => {
              const isPinned = pinnedBillIds.includes(bill.id);
              const isSelected = selectedBill?.id === bill.id;
              return (
                <div
                  key={bill.id}
                  onClick={() => {
                    setSelectedBill(bill);
                    setMobileMenuOpen(false);
                  }}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedBill(bill);
                      setMobileMenuOpen(false);
                    }
                  }}
                  className={`group flex items-center justify-between gap-2 px-3 py-2 rounded-full text-xs cursor-pointer transition ${
                    isPinned || isSelected
                      ? "bg-[#DCE7F9] text-[#041E49] font-medium"
                      : "text-[#3C4043] hover:bg-[#E4E9F1]"
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <FileText
                      className={`w-3.5 h-3.5 shrink-0 ${
                        isPinned ? "text-[#0B57D0]" : "text-[#5F6368]"
                      }`}
                    />
                    <span className="truncate">
                      {t(uiLang, "billNo")} #{bill.id} • {formatBillDateLabel(bill.created_at, uiLang)}
                    </span>
                  </div>
                  <button
                    type="button"
                    aria-label={isPinned ? t(uiLang, "unpinBill") : t(uiLang, "pinBill")}
                    onClick={(e) => {
                      e.stopPropagation();
                      togglePinBill(bill.id);
                    }}
                    className={`p-1 rounded-full shrink-0 transition ${
                      isPinned
                        ? "text-[#0B57D0]"
                        : "text-[#747775] opacity-60 group-hover:opacity-100 hover:text-[#1F2937]"
                    }`}
                  >
                    <Pin className={`w-3.5 h-3.5 ${isPinned ? "fill-[#0B57D0]" : ""}`} />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="h-screen flex bg-[#F8FAFD] overflow-hidden">
      {/* Desktop Sidebar */}
      <aside className="hidden md:block w-[268px] shrink-0 border-r border-[#E3E8F0]">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer Sidebar */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-slate-900/35 backdrop-blur-[1px]"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative w-[280px] max-w-[85vw] h-full shadow-2xl z-10">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Gemini Canvas */}
      <div className="flex-1 flex flex-col min-w-0 gemini-canvas-bg relative overflow-hidden">
        {/* Subtle bottom-right Gemini sparkle watermark */}
        <svg
          viewBox="0 0 64 64"
          fill="none"
          className="pointer-events-none absolute right-6 bottom-6 w-14 h-14 text-white/70 opacity-60 z-0"
          aria-hidden="true"
        >
          <path
            d="M32 4C34.2 19.5 44.5 29.8 60 32C44.5 34.2 34.2 44.5 32 60C29.8 44.5 19.5 34.2 4 32C19.5 29.8 29.8 19.5 32 4Z"
            fill="currentColor"
          />
        </svg>

        {/* Top Floating Header */}
        <header className="relative z-20 px-4 sm:px-7 pt-3.5 pb-2 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="md:hidden p-2 rounded-full bg-white/80 hover:bg-white border border-[#E2E8F0] text-[#3C4043] shadow-2xs"
              aria-label="Open menu"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="md:hidden flex items-center gap-2">
              <span className="text-base font-bold text-[#1F2937]">
                {t(uiLang, "appTitle")}
              </span>
            </div>
            {tab !== "chat" && (
              <span className="hidden md:inline-flex items-center px-3 py-1 rounded-full bg-white/80 border border-[#E2E8F0] text-xs font-semibold text-[#3C4043]">
                {tab === "customers"
                  ? t(uiLang, "tabCustomers")
                  : tab === "inventory"
                  ? t(uiLang, "tabInventory")
                  : tab === "sales"
                  ? t(uiLang, "tabSales")
                  : t(uiLang, "tabSettings")}
              </span>
            )}
          </div>

          {/* Top-Right Shop Info + Language Toggle + Avatar / Logout Popover */}
          <div className="flex items-center gap-2.5 relative" ref={profileRef}>
            <button
              type="button"
              onClick={toggleUiLang}
              className="px-3 py-1.5 rounded-full bg-white/85 hover:bg-white border border-[#DCE3EE] text-xs font-semibold text-[#0B57D0] shadow-2xs transition"
            >
              {uiLang === "en" ? "हिंदी" : "EN"}
            </button>

            <button
              type="button"
              onClick={() => setProfileMenuOpen((v) => !v)}
              className="flex items-center gap-2.5 pl-2 pr-1 py-1 rounded-full hover:bg-white/75 transition text-right"
            >
              <div className="hidden sm:block">
                <p className="text-[13.5px] font-semibold text-[#1F2937] leading-tight">
                  {shop.name}
                </p>
                <p className="text-[11px] text-[#5F6368] leading-tight">
                  {t(uiLang, "shopIdPrefix")}: {shop.shop_code}
                </p>
              </div>
              <div className="w-9 h-9 rounded-full bg-gradient-to-br from-[#D3E3FD] to-[#A8C7FA] text-[#041E49] font-bold text-sm flex items-center justify-center shadow-xs border border-white">
                {shopInitial}
              </div>
            </button>

            {profileMenuOpen && (
              <div className="absolute right-0 top-full mt-2 w-56 rounded-2xl bg-white shadow-[0_10px_32px_rgba(15,23,42,0.12)] border border-[#E2E8F0] p-2 z-50">
                <div className="px-3 py-2 border-b border-[#F1F5F9] mb-1">
                  <p className="text-xs font-bold text-[#1F2937] truncate">{shop.name}</p>
                  <p className="text-[11px] text-[#5F6368] truncate">
                    {user.username} ({user.role}) • {shop.shop_code}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setTab("settings");
                    setProfileMenuOpen(false);
                  }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-[#3C4043] hover:bg-[#F0F4F9] transition"
                >
                  <SettingsIcon className="w-4 h-4 text-[#5F6368]" />
                  <span>{t(uiLang, "tabSettings")}</span>
                </button>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-semibold text-[#1F2937] hover:bg-red-50 hover:text-red-700 transition"
                >
                  <LogOut className="w-4 h-4 text-[#5F6368]" />
                  <span>{t(uiLang, "logout")}</span>
                </button>
              </div>
            )}
          </div>
        </header>

        {/* Active Screen */}
        <main className="flex-1 min-h-0 overflow-y-auto relative z-10">
          {tab === "chat" && (
            <MainChatScreen
              shop={shop}
              uiLang={uiLang}
              mode={chatMode}
              onModeChange={setChatMode}
              newBillSignal={newBillSignal}
              onBillCommitted={loadRecentBills}
            />
          )}
          {tab === "customers" && <CustomersScreen uiLang={uiLang} />}
          {tab === "inventory" && <InventoryScreen user={user} uiLang={uiLang} />}
          {tab === "sales" && <SalesScreen uiLang={uiLang} />}
          {tab === "settings" && (
            <SettingsScreen
              shop={shop}
              user={user}
              uiLang={uiLang}
              onToggleUiLang={toggleUiLang}
              onShopUpdated={setShop}
              onLogout={handleLogout}
            />
          )}
        </main>
      </div>

      {/* Previous Bill Detail Modal */}
      <BillDetailModal
        bill={selectedBill}
        shop={shop}
        uiLang={uiLang}
        onClose={() => setSelectedBill(null)}
      />
    </div>
  );
}

export default App;
