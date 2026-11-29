import React, { useState } from "react";
import { Copy, LogOut } from "lucide-react";
import { api } from "../api";
import { GeminiSelect } from "../components/GeminiSelect";
import { t } from "../i18n";
import type { SessionUser, Shop, UiLang } from "../types";

interface Props {
  shop: Shop;
  user: SessionUser;
  uiLang: UiLang;
  onToggleUiLang: () => void;
  onShopUpdated: (s: Shop) => void;
  onLogout: () => void;
}

export const SettingsScreen: React.FC<Props> = ({
  shop,
  user,
  uiLang,
  onToggleUiLang,
  onShopUpdated,
  onLogout,
}) => {
  const [name, setName] = useState(shop.name);
  const [city, setCity] = useState(shop.city);
  const [language, setLanguage] = useState(shop.language);
  const [upiId, setUpiId] = useState(shop.upi_id);
  const [msg, setMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const isOwner = user.role === "owner";

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      const updated = await api.updateSettings({ name, city, language, upi_id: upiId });
      onShopUpdated(updated);
      setMsg("Saved!");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed");
    }
  };

  return (
    <div className="p-4 sm:p-6 max-w-xl mx-auto space-y-4">
      <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5 flex items-center justify-between">
        <div>
          <p className="text-xs font-medium text-[#5F6368]">{t(uiLang, "shopCode")}</p>
          <p className="text-2xl font-mono font-bold tracking-wider text-[#0B57D0] mt-0.5">
            {shop.shop_code}
          </p>
          <p className="text-xs text-[#5F6368] mt-1">
            {user.username} ({user.role})
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            navigator.clipboard?.writeText(shop.shop_code);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
          className="px-4 py-2 rounded-full bg-[#E8F0FE] hover:bg-[#D3E3FD] text-[#0B57D0] text-xs font-semibold flex items-center gap-1.5 transition"
        >
          <Copy className="w-4 h-4" />
          {copied ? "Copied" : "Copy"}
        </button>
      </div>

      <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5 flex items-center justify-between">
        <span className="text-sm font-medium text-[#1F2937]">UI Language / भाषा</span>
        <button
          type="button"
          onClick={onToggleUiLang}
          className="px-4 py-2 rounded-full bg-[#F0F4F9] hover:bg-[#D3E3FD] text-[#041E49] text-xs font-semibold transition"
        >
          {uiLang === "en" ? "Switch to हिंदी" : "Switch to English"}
        </button>
      </div>

      <form
        onSubmit={handleSave}
        className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5 space-y-3.5"
      >
        {!isOwner && (
          <p className="text-xs text-[#B06000] bg-[#FEF7E0] border border-[#FDE293] p-3 rounded-2xl">
            {t(uiLang, "ownerOnlyNote")}
          </p>
        )}
        <div>
          <label className="block text-xs font-medium text-[#5F6368] mb-1">
            {t(uiLang, "shopName")}
          </label>
          <input
            disabled={!isOwner}
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm disabled:bg-[#F8FAFD] outline-none focus:ring-2 focus:ring-[#1A73E8]"
          />
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="block text-xs font-medium text-[#5F6368] mb-1">
              {t(uiLang, "city")}
            </label>
            <input
              disabled={!isOwner}
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm disabled:bg-[#F8FAFD] outline-none focus:ring-2 focus:ring-[#1A73E8]"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#5F6368] mb-1">
              {t(uiLang, "language")}
            </label>
            <GeminiSelect
              disabled={!isOwner}
              value={language}
              onChange={setLanguage}
              ariaLabel={t(uiLang, "language")}
              options={[
                { value: "hi", label: "Hindi" },
                { value: "en", label: "English" },
                { value: "mr", label: "Marathi" },
                { value: "ta", label: "Tamil" },
                { value: "te", label: "Telugu" },
                { value: "bn", label: "Bengali" },
                { value: "gu", label: "Gujarati" },
              ]}
            />
          </div>
        </div>
        <div>
          <label className="block text-xs font-medium text-[#5F6368] mb-1">
            {t(uiLang, "upiId")}
          </label>
          <input
            disabled={!isOwner}
            value={upiId}
            onChange={(e) => setUpiId(e.target.value)}
            placeholder="merchant@upi"
            className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm disabled:bg-[#F8FAFD] outline-none focus:ring-2 focus:ring-[#1A73E8]"
          />
        </div>

        {msg && <p className="text-xs text-[#0B57D0] font-semibold">{msg}</p>}

        {isOwner && (
          <button
            type="submit"
            className="w-full py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition"
          >
            {t(uiLang, "saveSettings")}
          </button>
        )}
      </form>

      <button
        type="button"
        onClick={onLogout}
        className="w-full py-2.5 rounded-full border border-red-200 text-red-600 bg-white/95 hover:bg-red-50 text-sm font-semibold flex items-center justify-center gap-2 transition"
      >
        <LogOut className="w-4 h-4" />
        {t(uiLang, "logout")}
      </button>
    </div>
  );
};
