import React, { useState } from "react";
import { Store } from "lucide-react";
import { api, setStoredToken } from "../api";
import { GeminiSelect } from "../components/GeminiSelect";
import { t } from "../i18n";
import type { SessionUser, Shop, UiLang } from "../types";

interface Props {
  uiLang: UiLang;
  onToggleUiLang: () => void;
  onAuth: (shop: Shop, user: SessionUser) => void;
}

export const EntryScreen: React.FC<Props> = ({ uiLang, onToggleUiLang, onAuth }) => {
  const [tab, setTab] = useState<"create" | "join" | "login">("create");
  const [shopName, setShopName] = useState("");
  const [city, setCity] = useState("");
  const [language, setLanguage] = useState("hi");
  const [upiId, setUpiId] = useState("");
  const [shopCode, setShopCode] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      let res;
      if (tab === "create") {
        res = await api.createShop({
          shop_name: shopName,
          city,
          language,
          upi_id: upiId,
          username,
          password,
        });
      } else if (tab === "join") {
        res = await api.joinShop({ shop_code: shopCode, username, password });
      } else {
        res = await api.login({ shop_code: shopCode, username, password });
      }
      setStoredToken(res.token);
      onAuth(res.shop, res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen gemini-canvas-bg flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md bg-white/95 backdrop-blur-md rounded-3xl shadow-[0_14px_45px_rgba(15,23,42,0.08)] border border-[#E2E8F0] p-6 space-y-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-2xl bg-[#E8F0FE] text-[#0B57D0]">
              <Store className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-[#1F2937]">{t(uiLang, "appTitle")}</h1>
              <p className="text-xs text-[#5F6368]">{t(uiLang, "subtitle")}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onToggleUiLang}
            className="px-3.5 py-1.5 rounded-full text-xs font-semibold border border-[#DCE3EE] text-[#0B57D0] hover:bg-[#E8F0FE] transition"
          >
            {uiLang === "en" ? "हिंदी" : "EN"}
          </button>
        </div>

        <div className="grid grid-cols-3 gap-1 bg-[#F0F4F9] p-1 rounded-full">
          {(["create", "join", "login"] as const).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => {
                setTab(k);
                setError(null);
              }}
              className={`py-2 rounded-full text-xs font-semibold transition ${
                tab === k
                  ? "bg-[#D3E3FD] text-[#041E49] shadow-2xs"
                  : "text-[#5F6368] hover:text-[#1F2937]"
              }`}
            >
              {t(uiLang, k === "create" ? "createShop" : k === "join" ? "joinShop" : "login")}
            </button>
          ))}
        </div>

        {error && (
          <div className="p-3 rounded-2xl bg-red-50 border border-red-200 text-red-700 text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3">
          {tab === "create" ? (
            <>
              <div>
                <label className="block text-xs font-medium text-[#5F6368] mb-1">
                  {t(uiLang, "shopName")}
                </label>
                <input
                  required
                  value={shopName}
                  onChange={(e) => setShopName(e.target.value)}
                  placeholder="Sharma Kirana"
                  className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm focus:ring-2 focus:ring-[#1A73E8] outline-none"
                />
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-xs font-medium text-[#5F6368] mb-1">
                    {t(uiLang, "city")}
                  </label>
                  <input
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    placeholder="Jaipur"
                    className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm focus:ring-2 focus:ring-[#1A73E8] outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#5F6368] mb-1">
                    {t(uiLang, "language")}
                  </label>
                  <GeminiSelect
                    value={language}
                    onChange={setLanguage}
                    ariaLabel={t(uiLang, "language")}
                    options={[
                      { value: "hi", label: "Hindi (हिंदी)" },
                      { value: "en", label: "English" },
                      { value: "mr", label: "Marathi (मराठी)" },
                      { value: "ta", label: "Tamil (தமிழ்)" },
                      { value: "te", label: "Telugu (తెలుగు)" },
                      { value: "bn", label: "Bengali (বাংলা)" },
                      { value: "gu", label: "Gujarati (ગુજરાતી)" },
                    ]}
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-[#5F6368] mb-1">
                  {t(uiLang, "upiId")}
                </label>
                <input
                  value={upiId}
                  onChange={(e) => setUpiId(e.target.value)}
                  placeholder="shop@upi"
                  className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm focus:ring-2 focus:ring-[#1A73E8] outline-none"
                />
              </div>
            </>
          ) : (
            <div>
              <label className="block text-xs font-medium text-[#5F6368] mb-1">
                {t(uiLang, "shopCode")}
              </label>
              <input
                required
                value={shopCode}
                onChange={(e) => setShopCode(e.target.value.toUpperCase())}
                placeholder="ABC123"
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm font-mono uppercase focus:ring-2 focus:ring-[#1A73E8] outline-none"
              />
            </div>
          )}

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-xs font-medium text-[#5F6368] mb-1">
                {t(uiLang, "username")}
              </label>
              <input
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm focus:ring-2 focus:ring-[#1A73E8] outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#5F6368] mb-1">
                {t(uiLang, "password")}
              </label>
              <input
                required
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm focus:ring-2 focus:ring-[#1A73E8] outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-3 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white font-semibold text-sm transition disabled:opacity-60 shadow-xs"
          >
            {loading ? "..." : t(uiLang, "submit")}
          </button>
        </form>
      </div>
    </div>
  );
};
