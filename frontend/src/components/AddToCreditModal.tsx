import React, { useEffect, useMemo, useState } from "react";
import { Check, Plus, Search, UserPlus, X } from "lucide-react";
import { api } from "../api";
import { t } from "../i18n";
import type { CommittedTransaction, CustomerRecord, UiLang } from "../types";

interface Props {
  open: boolean;
  transaction: CommittedTransaction | null;
  uiLang: UiLang;
  busy: boolean;
  suggestedName?: string;
  onSelectCustomer: (payload: { customer_id?: number; customer_name?: string }) => void;
  onClose: () => void;
}

export const AddToCreditModal: React.FC<Props> = ({
  open,
  transaction,
  uiLang,
  busy,
  suggestedName = "",
  onSelectCustomer,
  onClose,
}) => {
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState(suggestedName);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [creatingNew, setCreatingNew] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setSearch(suggestedName);
    setSelectedId(null);
    setCreatingNew(false);
    setNewName(suggestedName);
    setNewPhone("");
    setErr(null);
    setLoading(true);
    api
      .listCustomers()
      .then((res) => setCustomers(res.customers))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [open, suggestedName]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return customers;
    return customers.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.customer_code.toLowerCase().includes(q) ||
        String(c.id) === q ||
        c.phone.toLowerCase().includes(q)
    );
  }, [customers, search]);

  if (!open || !transaction) return null;

  const exactMatchExists = customers.some(
    (c) => c.name.toLowerCase() === search.trim().toLowerCase()
  );

  const handleConfirmExisting = (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedId === null || busy) return;
    onSelectCustomer({ customer_id: selectedId });
  };

  const handleCreateAndAssign = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newName.trim();
    if (!clean || busy) return;
    setErr(null);
    try {
      const created = await api.createCustomer({
        name: clean,
        phone: newPhone.trim(),
      });
      onSelectCustomer({ customer_id: created.id });
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to create customer");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full sm:max-w-lg bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] flex flex-col max-h-[85vh] overflow-hidden"
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#EEF2F6] bg-[#F8FAFD] flex items-start justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-[#1F2937]">
              {t(uiLang, "creditModalTitle")}
            </h3>
            <p className="text-xs text-[#5F6368] mt-0.5">
              {t(uiLang, "billNo")} #{transaction.id} •{" "}
              <span className="font-bold text-[#0B57D0]">
                ₹{transaction.total_amount.toFixed(2)}
              </span>{" "}
              — {t(uiLang, "creditModalSubtitle")}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t(uiLang, "close")}
            className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#E8EEF7] transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {creatingNew ? (
          <form onSubmit={handleCreateAndAssign} className="p-5 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#0B57D0] uppercase tracking-wider">
                {t(uiLang, "addCustomer")}
              </span>
              <button
                type="button"
                onClick={() => setCreatingNew(false)}
                className="text-xs text-[#5F6368] hover:text-[#1F2937] font-medium"
              >
                ← Back to list
              </button>
            </div>
            <input
              required
              autoFocus
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder={t(uiLang, "customerName")}
              className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
            />
            <input
              value={newPhone}
              onChange={(e) => setNewPhone(e.target.value)}
              placeholder={t(uiLang, "customerPhone")}
              className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
            />
            {err && <p className="text-xs text-red-600">{err}</p>}
            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setCreatingNew(false)}
                className="flex-1 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-xs font-semibold hover:bg-[#F8FAFD]"
              >
                {t(uiLang, "cancel")}
              </button>
              <button
                type="submit"
                disabled={busy || !newName.trim()}
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold disabled:opacity-40 transition"
              >
                {busy ? t(uiLang, "processing") : t(uiLang, "confirmAddCredit")}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleConfirmExisting} className="flex-1 flex flex-col min-h-0">
            <div className="p-4 pb-2 space-y-2.5">
              <div className="relative">
                <Search className="w-4 h-4 text-[#747775] absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  autoFocus
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder={t(uiLang, "selectCustomerPlaceholder")}
                  className="w-full pl-10 pr-4 py-2.5 bg-[#F8FAFD] border border-[#DCE3EE] rounded-full text-sm outline-none focus:bg-white focus:ring-2 focus:ring-[#1A73E8]"
                />
              </div>

              <button
                type="button"
                onClick={() => {
                  setNewName(search.trim());
                  setCreatingNew(true);
                }}
                className="w-full px-3.5 py-2 rounded-2xl border border-dashed border-[#A8C7FA] bg-[#F8FAFD] hover:bg-[#E8F0FE] text-[#0B57D0] text-xs font-semibold flex items-center justify-center gap-1.5 transition"
              >
                <UserPlus className="w-3.5 h-3.5" />
                <span>
                  {search.trim() && !exactMatchExists
                    ? `${t(uiLang, "createNewCustomerNamed")} "${search.trim()}"`
                    : t(uiLang, "addCustomer")}
                </span>
              </button>
            </div>

            <div className="flex-1 overflow-y-auto px-4 pb-4 space-y-2">
              {loading ? (
                <p className="text-xs text-[#5F6368] text-center py-6">Loading...</p>
              ) : filtered.length === 0 ? (
                <p className="text-xs text-[#747775] text-center py-6">
                  {customers.length === 0
                    ? t(uiLang, "noCustomersYet")
                    : t(uiLang, "noMatchingCustomers")}
                </p>
              ) : (
                filtered.map((c) => {
                  const isSelected = selectedId === c.id;
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setSelectedId(c.id)}
                      className={`w-full text-left px-3.5 py-2.5 rounded-2xl border transition flex items-center justify-between gap-2 ${
                        isSelected
                          ? "border-[#1A73E8] bg-[#E8F0FE] text-[#041E49] ring-1 ring-[#1A73E8]"
                          : "border-[#E2E8F0] hover:border-[#A8C7FA] bg-white text-[#1F2937]"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-mono font-bold px-2 py-0.5 rounded-full bg-[#F0F4F9] text-[#041E49]">
                            {c.customer_code}
                          </span>
                          <span className="text-sm font-bold truncate">{c.name}</span>
                        </div>
                        <p className="text-[11px] text-[#5F6368] mt-0.5">
                          {c.purchase_count} purchases • Outstanding: ₹
                          {c.outstanding_amount.toFixed(2)}
                        </p>
                      </div>
                      {isSelected ? (
                        <Check className="w-4 h-4 text-[#0B57D0] shrink-0" />
                      ) : (
                        <Plus className="w-4 h-4 text-[#747775] shrink-0" />
                      )}
                    </button>
                  );
                })
              )}
            </div>

            <div className="px-5 py-3.5 border-t border-[#EEF2F6] bg-white flex items-center gap-2.5">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-xs font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "choiceModalVoiceInstead")}
              </button>
              <button
                type="submit"
                disabled={selectedId === null || busy}
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {busy ? t(uiLang, "processing") : t(uiLang, "confirmAddCredit")}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
