import React, { useEffect, useMemo, useState } from "react";
import {
  Check,
  CreditCard,
  History,
  Pencil,
  Phone,
  Plus,
  Search,
  Trash2,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { api } from "../api";
import { t } from "../i18n";
import type {
  CommittedTransaction,
  CustomerLedgerEntry,
  CustomerRecord,
  CustomerSummary,
  UiLang,
} from "../types";

type CustomerFilter = "all" | "due" | "settled";

interface Props {
  uiLang: UiLang;
}

export const CustomersScreen: React.FC<Props> = ({ uiLang }) => {
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);
  const [summary, setSummary] = useState<CustomerSummary>({
    total_customers: 0,
    total_outstanding: 0,
    total_credit_sales: 0,
    due_customers: 0,
  });
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<CustomerFilter>("all");
  const [msg, setMsg] = useState<{ text: string; isError?: boolean } | null>(null);

  // Add Customer Modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [addName, setAddName] = useState("");
  const [addPhone, setAddPhone] = useState("");
  const [addOpening, setAddOpening] = useState("");

  // Edit Customer Modal
  const [editingCust, setEditingCust] = useState<CustomerRecord | null>(null);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");

  // Receive Payment Modal
  const [payingCust, setPayingCust] = useState<CustomerRecord | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [payNote, setPayNote] = useState("");

  // Customer Ledger / History Modal
  const [detailCust, setDetailCust] = useState<CustomerRecord | null>(null);
  const [detailLedger, setDetailLedger] = useState<CustomerLedgerEntry[]>([]);
  const [detailTxs, setDetailTxs] = useState<CommittedTransaction[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = async () => {
    const res = await api.listCustomers();
    setCustomers(res.customers);
    setSummary(res.summary);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const counts = useMemo(() => {
    let due = 0;
    let settled = 0;
    for (const c of customers) {
      if (c.outstanding_amount > 0) due++;
      else settled++;
    }
    return { all: customers.length, due, settled };
  }, [customers]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return customers.filter((c) => {
      if (filter === "due" && c.outstanding_amount <= 0) return false;
      if (filter === "settled" && c.outstanding_amount > 0) return false;
      if (!q) return true;
      return (
        c.name.toLowerCase().includes(q) ||
        c.customer_code.toLowerCase().includes(q) ||
        String(c.id) === q ||
        c.phone.toLowerCase().includes(q)
      );
    });
  }, [customers, search, filter]);

  const openHistory = async (c: CustomerRecord) => {
    setDetailCust(c);
    setDetailLoading(true);
    try {
      const res = await api.getCustomerDetail(c.id);
      setDetailCust(res.customer);
      setDetailLedger(res.ledger);
      setDetailTxs(res.transactions);
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to load customer history",
        isError: true,
      });
    } finally {
      setDetailLoading(false);
    }
  };

  const handleAddCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api.createCustomer({
        name: addName.trim(),
        phone: addPhone.trim(),
        outstanding_amount: addOpening ? Number(addOpening) : 0,
      });
      setAddName("");
      setAddPhone("");
      setAddOpening("");
      setShowAddModal(false);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to add customer",
        isError: true,
      });
    }
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingCust) return;
    setMsg(null);
    try {
      await api.updateCustomer(editingCust.id, {
        name: editName.trim(),
        phone: editPhone.trim(),
      });
      setEditingCust(null);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to update customer",
        isError: true,
      });
    }
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!payingCust) return;
    setMsg(null);
    try {
      const res = await api.payCustomerCredit(payingCust.id, {
        amount: Number(payAmount),
        note: payNote.trim(),
      });
      setPayingCust(null);
      setPayAmount("");
      setPayNote("");
      setMsg({
        text: `Recorded ₹${Number(payAmount).toFixed(2)} payment from ${res.customer.name}. Remaining: ₹${res.customer.outstanding_amount.toFixed(2)}`,
      });
      await load();
      if (detailCust && detailCust.id === res.customer.id) {
        await openHistory(res.customer);
      }
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to record payment",
        isError: true,
      });
    }
  };

  const handleDeleteCustomer = async (c: CustomerRecord) => {
    setMsg(null);
    try {
      await api.deleteCustomer(c.id);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to delete customer",
        isError: true,
      });
    }
  };

  const formatDate = (iso: string) => {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(uiLang === "hi" ? "hi-IN" : "en-IN", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  };

  return (
    <div className="p-3 sm:p-6 max-w-5xl mx-auto space-y-4">
      {/* Top Summary Cards */}
      <div className="grid grid-cols-3 gap-2.5 sm:gap-3.5">
        <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-4 sm:p-5">
          <p className="text-[11px] sm:text-xs font-medium text-[#5F6368]">
            {t(uiLang, "totalCustomersLabel")}
          </p>
          <p className="text-xl sm:text-3xl font-extrabold text-[#1F2937] mt-1 tabular-nums">
            {summary.total_customers}
          </p>
        </div>
        <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-4 sm:p-5">
          <p className="text-[11px] sm:text-xs font-medium text-[#5F6368]">
            {t(uiLang, "totalOutstandingLabel")}
          </p>
          <p className="text-xl sm:text-3xl font-extrabold text-[#B06000] mt-1 tabular-nums">
            ₹{summary.total_outstanding.toFixed(2)}
          </p>
        </div>
        <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-4 sm:p-5">
          <p className="text-[11px] sm:text-xs font-medium text-[#5F6368]">
            {t(uiLang, "dueCustomersLabel")}
          </p>
          <p className="text-xl sm:text-3xl font-extrabold text-[#0B57D0] mt-1 tabular-nums">
            {summary.due_customers}
          </p>
        </div>
      </div>

      {/* Search + Add Customer */}
      <div className="flex flex-col sm:flex-row gap-2.5">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-[#747775] absolute left-4 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t(uiLang, "searchCustomers")}
            className="w-full pl-11 pr-4 py-2.5 bg-white/95 border border-[#DFE3EB] rounded-full text-sm shadow-2xs focus:ring-2 focus:ring-[#1A73E8] focus:border-[#1A73E8] outline-none"
          />
        </div>
        <button
          type="button"
          onClick={() => setShowAddModal(true)}
          className="px-5 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold inline-flex items-center justify-center gap-1.5 shadow-xs transition shrink-0"
        >
          <UserPlus className="w-4 h-4" />
          <span>{t(uiLang, "addCustomer")}</span>
        </button>
      </div>

      {/* Filter Pills */}
      <div className="flex items-center gap-2 overflow-x-auto pb-1">
        {(
          [
            { id: "all", label: `${t(uiLang, "filterAll")} (${counts.all})` },
            { id: "due", label: `${t(uiLang, "filterCreditDue")} (${counts.due})` },
            { id: "settled", label: `${t(uiLang, "filterSettled")} (${counts.settled})` },
          ] as const
        ).map((pill) => {
          const active = filter === pill.id;
          return (
            <button
              key={pill.id}
              type="button"
              onClick={() => setFilter(pill.id)}
              className={`px-4 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap transition ${
                active
                  ? "bg-[#D3E3FD] text-[#041E49] shadow-2xs"
                  : "bg-white/85 border border-[#DCE3EE] text-[#3C4043] hover:bg-white"
              }`}
            >
              {pill.label}
            </button>
          );
        })}
      </div>

      {msg && (
        <div
          className={`px-4 py-3 rounded-2xl text-xs font-medium ${
            msg.isError
              ? "bg-red-50 text-red-700 border border-red-200"
              : "bg-[#E6F4EA] text-[#137333] border border-[#CEEAD6]"
          }`}
        >
          {msg.text}
        </div>
      )}

      {/* Main Customers Table Card */}
      <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_24px_rgba(15,23,42,0.04)] overflow-hidden">
        <div className="px-5 py-3 bg-[#F8FAFD] border-b border-[#EEF2F6] text-[11px] font-semibold tracking-wider text-[#5F6368] uppercase flex items-center gap-2">
          <Users className="w-3.5 h-3.5 text-[#0B57D0]" />
          <span>
            {t(uiLang, "customersHeader")} ({filtered.length})
          </span>
        </div>

        {/* Desktop Table */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#EEF2F6] text-[11px] font-semibold tracking-wider text-[#747775] uppercase bg-white">
                <th className="py-3 px-5 w-28">{t(uiLang, "colCustomerId")}</th>
                <th className="py-3 px-4">{t(uiLang, "colCustomerName")}</th>
                <th className="py-3 px-4 w-28 text-center">{t(uiLang, "colPurchases")}</th>
                <th className="py-3 px-4 w-40 text-right">{t(uiLang, "colOutstanding")}</th>
                <th className="py-3 px-4 w-40 text-right">{t(uiLang, "colTotalPurchased")}</th>
                <th className="py-3 px-5 w-44 text-right">{t(uiLang, "colActions")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F1F5F9]">
              {filtered.map((c) => (
                <tr key={c.id} className="hover:bg-[#F8FAFD]/80 transition">
                  <td className="py-3.5 px-5 align-middle">
                    <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-[#F0F4F9] text-[#041E49] text-xs font-mono font-bold">
                      {c.customer_code}
                    </span>
                  </td>
                  <td className="py-3.5 px-4 align-middle">
                    <button
                      type="button"
                      onClick={() => openHistory(c)}
                      className="text-left group"
                    >
                      <p className="text-sm font-bold text-[#1F2937] group-hover:text-[#0B57D0] transition">
                        {c.name}
                      </p>
                      {c.phone && (
                        <p className="text-[11px] text-[#5F6368] flex items-center gap-1 mt-0.5">
                          <Phone className="w-3 h-3" />
                          {c.phone}
                        </p>
                      )}
                    </button>
                  </td>
                  <td className="py-3.5 px-4 align-middle text-center">
                    <span className="inline-flex items-center justify-center min-w-[2rem] px-2.5 py-0.5 rounded-full bg-[#E8F0FE] text-[#0B57D0] text-xs font-bold tabular-nums">
                      {c.purchase_count}
                    </span>
                  </td>
                  <td className="py-3.5 px-4 align-middle text-right">
                    {c.outstanding_amount > 0 ? (
                      <span className="inline-flex items-center px-3 py-1 rounded-full bg-[#FEF7E0] text-[#B06000] border border-[#FDE293] text-xs font-bold tabular-nums">
                        ₹{c.outstanding_amount.toFixed(2)}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-[#E6F4EA] text-[#137333] text-xs font-semibold tabular-nums">
                        <Check className="w-3 h-3" />₹0.00
                      </span>
                    )}
                  </td>
                  <td className="py-3.5 px-4 align-middle text-right text-sm font-bold text-[#1F2937] tabular-nums">
                    ₹{c.total_purchased.toFixed(2)}
                  </td>
                  <td className="py-3.5 px-5 align-middle text-right">
                    <div className="inline-flex items-center gap-1">
                      {c.outstanding_amount > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setPayingCust(c);
                            setPayAmount(String(c.outstanding_amount));
                            setPayNote("");
                          }}
                          className="px-2.5 py-1 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-[11px] font-semibold transition"
                        >
                          {t(uiLang, "recordPayment")}
                        </button>
                      )}
                      <button
                        type="button"
                        aria-label={`History for ${c.name}`}
                        onClick={() => openHistory(c)}
                        className="p-1.5 rounded-full text-[#5F6368] hover:text-[#0B57D0] hover:bg-[#E8F0FE] transition"
                      >
                        <History className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Edit ${c.name}`}
                        onClick={() => {
                          setEditingCust(c);
                          setEditName(c.name);
                          setEditPhone(c.phone);
                        }}
                        className="p-1.5 rounded-full text-[#5F6368] hover:text-[#0B57D0] hover:bg-[#E8F0FE] transition"
                      >
                        <Pencil className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${c.name}`}
                        onClick={() => handleDeleteCustomer(c)}
                        className="p-1.5 rounded-full text-[#5F6368] hover:text-red-600 hover:bg-red-50 transition"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Mobile Cards */}
        <div className="md:hidden divide-y divide-[#F1F5F9]">
          {filtered.map((c) => (
            <div key={c.id} className="p-4 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#F0F4F9] text-[#041E49] font-mono font-bold">
                      {c.customer_code}
                    </span>
                    <span className="text-sm font-bold text-[#1F2937]">{c.name}</span>
                  </div>
                  {c.phone && (
                    <p className="text-[11px] text-[#5F6368] flex items-center gap-1 mt-0.5">
                      <Phone className="w-3 h-3" />
                      {c.phone}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={`History for ${c.name}`}
                    onClick={() => openHistory(c)}
                    className="p-1.5 rounded-full text-[#5F6368] hover:text-[#0B57D0] hover:bg-[#E8F0FE]"
                  >
                    <History className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Edit ${c.name}`}
                    onClick={() => {
                      setEditingCust(c);
                      setEditName(c.name);
                      setEditPhone(c.phone);
                    }}
                    className="p-1.5 rounded-full text-[#5F6368] hover:text-[#0B57D0] hover:bg-[#E8F0FE]"
                  >
                    <Pencil className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${c.name}`}
                    onClick={() => handleDeleteCustomer(c)}
                    className="p-1.5 rounded-full text-[#5F6368] hover:text-red-600 hover:bg-red-50"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 rounded-2xl bg-[#F8FAFD] border border-[#E6ECF5] px-3 py-2 text-[11px]">
                <div>
                  <div className="text-[#747775] font-medium">{t(uiLang, "colPurchases")}</div>
                  <div className="font-bold text-[#0B57D0] tabular-nums">{c.purchase_count}</div>
                </div>
                <div>
                  <div className="text-[#747775] font-medium">{t(uiLang, "colOutstanding")}</div>
                  <div
                    className={`font-bold tabular-nums ${
                      c.outstanding_amount > 0 ? "text-[#B06000]" : "text-[#137333]"
                    }`}
                  >
                    ₹{c.outstanding_amount.toFixed(2)}
                  </div>
                </div>
                <div>
                  <div className="text-[#747775] font-medium">{t(uiLang, "colTotalPurchased")}</div>
                  <div className="font-semibold text-[#1F2937] tabular-nums">
                    ₹{c.total_purchased.toFixed(2)}
                  </div>
                </div>
              </div>

              {c.outstanding_amount > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setPayingCust(c);
                    setPayAmount(String(c.outstanding_amount));
                    setPayNote("");
                  }}
                  className="w-full py-2 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
                >
                  {t(uiLang, "recordPayment")}
                </button>
              )}
            </div>
          ))}
        </div>

        {filtered.length === 0 && (
          <div className="py-10 px-4 text-center text-xs text-[#747775]">
            {customers.length === 0 ? t(uiLang, "noCustomersYet") : t(uiLang, "noMatchingCustomers")}
          </div>
        )}
      </div>

      {/* Add Customer Modal */}
      {showAddModal && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setShowAddModal(false)}
        >
          <form
            onSubmit={handleAddCustomer}
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#1F2937]">{t(uiLang, "addCustomer")}</h3>
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#F0F4F9]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-2.5">
              <input
                required
                autoFocus
                value={addName}
                onChange={(e) => setAddName(e.target.value)}
                placeholder={t(uiLang, "customerName")}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <input
                value={addPhone}
                onChange={(e) => setAddPhone(e.target.value)}
                placeholder={t(uiLang, "customerPhone")}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <input
                type="number"
                step="0.01"
                min="0"
                value={addOpening}
                onChange={(e) => setAddOpening(e.target.value)}
                placeholder={t(uiLang, "openingOutstanding")}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
            </div>
            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="flex-1 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-sm font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "cancel")}
              </button>
              <button
                type="submit"
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition inline-flex items-center justify-center gap-1.5"
              >
                <Plus className="w-4 h-4" />
                {t(uiLang, "addCustomer")}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Edit Customer Modal */}
      {editingCust && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setEditingCust(null)}
        >
          <form
            onSubmit={handleSaveEdit}
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#1F2937]">
                {t(uiLang, "editCustomer")} ({editingCust.customer_code})
              </h3>
              <button
                type="button"
                onClick={() => setEditingCust(null)}
                className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#F0F4F9]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-2.5">
              <input
                required
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                placeholder={t(uiLang, "customerName")}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <input
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                placeholder={t(uiLang, "customerPhone")}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
            </div>
            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setEditingCust(null)}
                className="flex-1 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-sm font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "cancel")}
              </button>
              <button
                type="submit"
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition"
              >
                {t(uiLang, "saveLine")}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Receive Payment Modal */}
      {payingCust && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setPayingCust(null)}
        >
          <form
            onSubmit={handleRecordPayment}
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-full bg-[#E8F0FE] text-[#0B57D0] flex items-center justify-center">
                  <CreditCard className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-[#1F2937]">{t(uiLang, "recordPayment")}</h3>
                  <p className="text-xs text-[#5F6368]">
                    {payingCust.name} ({payingCust.customer_code}) • Due ₹{payingCust.outstanding_amount.toFixed(2)}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setPayingCust(null)}
                className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#F0F4F9]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-[#5F6368]">
                  {t(uiLang, "paymentAmount")}
                </label>
                <button
                  type="button"
                  onClick={() => setPayAmount(String(payingCust.outstanding_amount))}
                  className="text-[11px] font-semibold text-[#0B57D0] hover:underline"
                >
                  {t(uiLang, "fullAmountChip")} (₹{payingCust.outstanding_amount.toFixed(2)})
                </button>
              </div>
              <input
                required
                type="number"
                step="0.01"
                min="0.01"
                max={payingCust.outstanding_amount}
                value={payAmount}
                onChange={(e) => setPayAmount(e.target.value)}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <input
                value={payNote}
                onChange={(e) => setPayNote(e.target.value)}
                placeholder={t(uiLang, "paymentNote")}
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
            </div>

            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setPayingCust(null)}
                className="flex-1 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-sm font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "cancel")}
              </button>
              <button
                type="submit"
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition"
              >
                {t(uiLang, "recordPayment")}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Customer History / Ledger Modal */}
      {detailCust && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setDetailCust(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-lg bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] flex flex-col max-h-[85vh] overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#EEF2F6] bg-[#F8FAFD] flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-[#1F2937]">
                  {detailCust.name}{" "}
                  <span className="text-xs font-mono text-[#0B57D0]">
                    ({detailCust.customer_code})
                  </span>
                </h3>
                <p className="text-xs text-[#5F6368]">
                  {t(uiLang, "customerHistory")} • {detailCust.purchase_count} purchases • Total ₹
                  {detailCust.total_purchased.toFixed(2)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetailCust(null)}
                className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#E8EEF7]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-4">
              <div className="flex items-center justify-between px-4 py-3 rounded-2xl bg-[#F8FAFD] border border-[#E2E8F0]">
                <span className="text-xs font-semibold text-[#5F6368]">
                  {t(uiLang, "colOutstanding")}
                </span>
                <span
                  className={`text-lg font-extrabold tabular-nums ${
                    detailCust.outstanding_amount > 0 ? "text-[#B06000]" : "text-[#137333]"
                  }`}
                >
                  ₹{detailCust.outstanding_amount.toFixed(2)}
                </span>
              </div>

              {detailLoading ? (
                <p className="text-xs text-[#5F6368] text-center py-4">Loading...</p>
              ) : (
                <div className="space-y-3">
                  {detailLedger.length === 0 ? (
                    <p className="text-xs text-[#747775] text-center py-4">No credit entries yet.</p>
                  ) : (
                    <div className="divide-y divide-[#F1F5F9] rounded-2xl border border-[#E8EEF5] px-4">
                      {detailLedger.map((entry) => {
                        const isCredit = entry.entry_type === "credit_added";
                        const linkedTx = entry.transaction_id
                          ? detailTxs.find((tx) => tx.id === entry.transaction_id)
                          : null;
                        return (
                          <div key={entry.id} className="py-3 space-y-1">
                            <div className="flex items-center justify-between text-xs">
                              <span className="font-semibold text-[#1F2937]">
                                {entry.note || (isCredit ? "Credit added" : "Payment received")}
                              </span>
                              <span
                                className={`font-bold tabular-nums ${
                                  isCredit ? "text-[#B06000]" : "text-[#137333]"
                                }`}
                              >
                                {isCredit ? "+" : "-"}₹{entry.amount.toFixed(2)}
                              </span>
                            </div>
                            {linkedTx && linkedTx.lines.length > 0 && (
                              <p className="text-[11px] text-[#5F6368]">
                                {linkedTx.lines
                                  .map((l) => `${l.item_name} (${l.qty} ${l.unit})`)
                                  .join(", ")}
                              </p>
                            )}
                            <p className="text-[10px] text-[#747775]">{formatDate(entry.created_at)}</p>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="px-5 py-3.5 border-t border-[#EEF2F6] bg-[#F8FAFD] flex items-center justify-between gap-2">
              {detailCust.outstanding_amount > 0 ? (
                <button
                  type="button"
                  onClick={() => {
                    setPayingCust(detailCust);
                    setPayAmount(String(detailCust.outstanding_amount));
                    setPayNote("");
                  }}
                  className="px-4 py-2 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
                >
                  {t(uiLang, "recordPayment")}
                </button>
              ) : (
                <span />
              )}
              <button
                type="button"
                onClick={() => setDetailCust(null)}
                className="px-5 py-2 rounded-full border border-[#DCE3EE] bg-white text-[#3C4043] text-xs font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "close")}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
