import React, { useEffect, useState } from "react";
import { api } from "../api";
import { t } from "../i18n";
import type { CommittedTransaction, SalesSummary, UiLang } from "../types";

interface Props {
  uiLang: UiLang;
}

export const SalesScreen: React.FC<Props> = ({ uiLang }) => {
  const [days, setDays] = useState<number>(1);
  const [summary, setSummary] = useState<SalesSummary | null>(null);
  const [txs, setTxs] = useState<CommittedTransaction[]>([]);

  useEffect(() => {
    api.getSalesSummary(days).then(setSummary).catch(() => {});
    api.getTransactions().then((r) => setTxs(r.transactions)).catch(() => {});
  }, [days]);

  return (
    <div className="p-4 sm:p-6 max-w-3xl mx-auto space-y-4">
      <div className="flex gap-2">
        {[
          { d: 1, label: t(uiLang, "salesToday") },
          { d: 7, label: t(uiLang, "sales7d") },
          { d: 30, label: t(uiLang, "sales30d") },
        ].map((opt) => (
          <button
            key={opt.d}
            type="button"
            onClick={() => setDays(opt.d)}
            className={`px-4 py-1.5 rounded-full text-xs font-semibold transition ${
              days === opt.d
                ? "bg-[#D3E3FD] text-[#041E49] shadow-2xs"
                : "bg-white/85 border border-[#DCE3EE] text-[#3C4043] hover:bg-white"
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {summary && (
        <div className="grid grid-cols-2 gap-3.5">
          <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5">
            <p className="text-xs font-medium text-[#5F6368]">{t(uiLang, "revenue")}</p>
            <p className="text-2xl sm:text-3xl font-extrabold text-[#0B57D0] mt-1">
              ₹{summary.total_revenue.toFixed(2)}
            </p>
          </div>
          <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5">
            <p className="text-xs font-medium text-[#5F6368]">{t(uiLang, "billsCount")}</p>
            <p className="text-2xl sm:text-3xl font-extrabold text-[#1F2937] mt-1">
              {summary.bill_count}
            </p>
          </div>
        </div>
      )}

      {summary && summary.top_items.length > 0 && (
        <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5 space-y-2.5">
          <h3 className="text-sm font-bold text-[#1F2937]">{t(uiLang, "topItems")}</h3>
          <div className="divide-y divide-[#F1F5F9] text-xs">
            {summary.top_items.map((it) => (
              <div key={`${it.item_name}-${it.unit}`} className="py-2.5 flex justify-between">
                <span className="font-medium text-[#1F2937]">
                  {it.item_name} ({it.total_qty} {it.unit})
                </span>
                <span className="font-bold text-[#0B57D0]">₹{it.total_sales.toFixed(2)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_20px_rgba(15,23,42,0.04)] p-5 space-y-2.5">
        <h3 className="text-sm font-bold text-[#1F2937]">{t(uiLang, "recentBills")}</h3>
        <div className="divide-y divide-[#F1F5F9]">
          {txs.map((tx) => (
            <div key={tx.id} className="py-3 space-y-1">
              <div className="flex justify-between text-xs font-semibold">
                <span className="text-[#1F2937] flex items-center gap-2">
                  <span>
                    {t(uiLang, "billNo")} #{tx.id}
                  </span>
                  {tx.payment_status === "credit" ? (
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-[#FEF7E0] text-[#B06000] font-semibold">
                      {t(uiLang, "creditBadge")}
                      {tx.customer_name ? `: ${tx.customer_name}` : ""}
                    </span>
                  ) : tx.payment_status === "paid" ? (
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-[#E6F4EA] text-[#137333] font-semibold">
                      {t(uiLang, "paidBadge")}
                    </span>
                  ) : null}
                </span>
                <span className="text-[#0B57D0]">₹{tx.total_amount.toFixed(2)}</span>
              </div>
              <p className="text-[11px] text-[#5F6368]">
                {tx.lines
                  .map((l) => `${l.item_name} (${l.qty} ${l.unit}) = ₹${l.line_total}`)
                  .join(", ")}
              </p>
            </div>
          ))}
          {txs.length === 0 && (
            <p className="text-xs text-[#747775] py-4 text-center">No bills yet.</p>
          )}
        </div>
      </div>
    </div>
  );
};
