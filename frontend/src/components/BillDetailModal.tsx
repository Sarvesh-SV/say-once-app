import React from "react";
import { QrCode, Receipt, X } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { t } from "../i18n";
import type { CommittedTransaction, Shop, UiLang } from "../types";

interface Props {
  bill: CommittedTransaction | null;
  shop: Shop;
  uiLang: UiLang;
  onClose: () => void;
}

export const BillDetailModal: React.FC<Props> = ({ bill, shop, uiLang, onClose }) => {
  if (!bill) return null;

  const upiUri = shop.upi_id
    ? `upi://pay?pa=${encodeURIComponent(shop.upi_id)}&pn=${encodeURIComponent(
        shop.name
      )}&am=${bill.total_amount.toFixed(2)}&cu=INR`
    : "";

  const formattedDate = (() => {
    const d = new Date(bill.created_at);
    if (Number.isNaN(d.getTime())) return bill.created_at;
    return d.toLocaleString(uiLang === "hi" ? "hi-IN" : "en-IN", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  })();

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/35 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
      onClick={onClose}
    >
      <div
        className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.16)] border border-[#E2E8F0] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-[#EEF2F6] flex items-center justify-between bg-[#F8FAFD]">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-full bg-[#D3E3FD] text-[#0B57D0] flex items-center justify-center">
              <Receipt className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[#1F2937] flex items-center gap-2">
                <span>
                  {t(uiLang, "billNo")} #{bill.id}
                </span>
                {bill.payment_status === "credit" ? (
                  <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#FEF7E0] text-[#B06000] font-semibold">
                    {t(uiLang, "creditBadge")}
                    {bill.customer_name ? `: ${bill.customer_name}` : ""}
                  </span>
                ) : bill.payment_status === "paid" ? (
                  <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#E6F4EA] text-[#137333] font-semibold">
                    {t(uiLang, "paidBadge")}
                  </span>
                ) : null}
              </h3>
              <p className="text-xs text-[#5F6368]">{formattedDate}</p>
            </div>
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

        <div className="p-5 space-y-4 max-h-[75vh] overflow-y-auto">
          <div className="divide-y divide-[#F1F5F9] rounded-2xl border border-[#E8EEF5] bg-[#FAFCFF] px-4">
            {bill.lines.map((ln) => (
              <div key={ln.id} className="py-2.5 flex items-center justify-between gap-3 text-sm">
                <div className="min-w-0">
                  <p className="font-semibold text-[#1F2937] truncate">{ln.item_name}</p>
                  <p className="text-xs text-[#5F6368]">
                    {ln.qty} {ln.unit} × ₹{ln.unit_price}
                  </p>
                </div>
                <span className="font-bold text-[#1F2937] shrink-0">
                  ₹{ln.line_total.toFixed(2)}
                </span>
              </div>
            ))}
          </div>

          <div className="flex items-center justify-between px-4 py-3 rounded-2xl bg-[#E8F0FE] text-[#041E49]">
            <span className="text-sm font-semibold">{t(uiLang, "total")}</span>
            <span className="text-xl font-extrabold text-[#0B57D0]">
              ₹{bill.total_amount.toFixed(2)}
            </span>
          </div>

          {upiUri ? (
            <div className="flex flex-col items-center gap-2 pt-1">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#0B57D0]">
                <QrCode className="w-4 h-4" />
                <span>UPI Payment QR</span>
              </div>
              <div className="p-3 bg-white rounded-2xl border border-[#E2E8F0] shadow-xs">
                <QRCodeSVG value={upiUri} size={132} />
              </div>
              <p className="text-xs text-[#5F6368] font-mono">{shop.upi_id}</p>
            </div>
          ) : null}
        </div>

        <div className="px-5 py-3.5 border-t border-[#EEF2F6] bg-[#F8FAFD] flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-5 py-2 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
          >
            {t(uiLang, "close")}
          </button>
        </div>
      </div>
    </div>
  );
};
