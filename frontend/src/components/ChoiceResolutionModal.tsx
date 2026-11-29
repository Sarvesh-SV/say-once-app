import React, { useEffect, useState } from "react";
import { Check, Plus, X } from "lucide-react";
import { t } from "../i18n";
import type { OpenQuestion, UiLang } from "../types";

interface Props {
  questions: OpenQuestion[];
  uiLang: UiLang;
  busy: boolean;
  onSubmit: (choices: Array<{ line_id: string; item_id: number | null }>) => void;
  onDismiss: () => void;
}

export const ChoiceResolutionModal: React.FC<Props> = ({
  questions,
  uiLang,
  busy,
  onSubmit,
  onDismiss,
}) => {
  const [selections, setSelections] = useState<Record<string, number | null>>({});

  useEffect(() => {
    setSelections({});
  }, [questions]);

  if (questions.length === 0) return null;

  const resolvedCount = questions.filter((q) =>
    Object.prototype.hasOwnProperty.call(selections, q.line_id)
  ).length;
  const allResolved = resolvedCount === questions.length;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!allResolved || busy) return;
    onSubmit(
      questions.map((q) => ({
        line_id: q.line_id,
        item_id: selections[q.line_id] ?? null,
      }))
    );
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4">
      <form
        onSubmit={handleSubmit}
        className="w-full sm:max-w-lg bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] flex flex-col max-h-[85vh] overflow-hidden"
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#EEF2F6] bg-[#F8FAFD] flex items-start justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-[#1F2937]">
              {t(uiLang, "choiceModalTitle")} ({resolvedCount}/{questions.length})
            </h3>
            <p className="text-xs text-[#5F6368] mt-0.5">
              {t(uiLang, "choiceModalSubtitle")}
            </p>
          </div>
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Close"
            className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#E8EEF7] transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Scrollable Item Choice Sections */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3.5 bg-[#F8FAFD]/60">
          {questions.map((q, idx) => {
            const hasChoice = Object.prototype.hasOwnProperty.call(selections, q.line_id);
            const selectedVal = selections[q.line_id];

            return (
              <div
                key={q.line_id}
                className="bg-white rounded-2xl border border-[#E2E8F0] p-4 space-y-3 shadow-2xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="text-[11px] font-semibold text-[#5F6368] uppercase">
                      Item {idx + 1}
                    </span>
                    <h4 className="text-sm font-bold text-[#1F2937]">
                      "{q.spoken}"{" "}
                      <span className="font-normal text-[#5F6368]">
                        ({q.qty} {q.unit})
                      </span>
                    </h4>
                  </div>
                  <span
                    className={`text-[11px] px-2.5 py-0.5 rounded-full font-semibold ${
                      hasChoice
                        ? "bg-[#E6F4EA] text-[#137333]"
                        : "bg-[#FEF7E0] text-[#B06000]"
                    }`}
                  >
                    {hasChoice ? t(uiLang, "resolvedTag") : t(uiLang, "unresolvedTag")}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {q.candidates.map((cand) => {
                    const isSelected = hasChoice && selectedVal === cand.id;
                    return (
                      <button
                        key={cand.id}
                        type="button"
                        onClick={() =>
                          setSelections((prev) => ({ ...prev, [q.line_id]: cand.id }))
                        }
                        className={`text-left px-3.5 py-2.5 rounded-2xl border text-xs transition flex items-center justify-between gap-2 ${
                          isSelected
                            ? "border-[#1A73E8] bg-[#E8F0FE] text-[#041E49] ring-1 ring-[#1A73E8]"
                            : "border-[#E2E8F0] hover:border-[#A8C7FA] bg-white text-[#1F2937]"
                        }`}
                      >
                        <div className="min-w-0">
                          <p className="font-semibold truncate">
                            {cand.name}
                            {cand.pack_size &&
                              !cand.name.toLowerCase().includes(cand.pack_size.toLowerCase()) && (
                                <span className="ml-1.5 text-[11px] font-medium text-[#0B57D0]">
                                  ({cand.pack_size})
                                </span>
                              )}
                          </p>
                          <p className="text-[11px] text-[#5F6368]">
                            ₹{cand.price} / {cand.unit}
                          </p>
                        </div>
                        {isSelected && <Check className="w-4 h-4 text-[#0B57D0] shrink-0" />}
                      </button>
                    );
                  })}

                  <button
                    type="button"
                    onClick={() =>
                      setSelections((prev) => ({ ...prev, [q.line_id]: null }))
                    }
                    className={`text-left px-3.5 py-2.5 rounded-2xl border text-xs transition flex items-center justify-between gap-2 ${
                      hasChoice && selectedVal === null
                        ? "border-[#B06000] bg-[#FEF7E0] text-[#7A4F01] ring-1 ring-[#B06000]"
                        : "border-dashed border-[#FDE293] hover:bg-[#FEF7E0]/60 bg-white text-[#B06000]"
                    }`}
                  >
                    <div className="flex items-center gap-1.5 font-semibold">
                      <Plus className="w-3.5 h-3.5" />
                      <span>{t(uiLang, "newItemChip").replace(/^\+\s*/, "")}</span>
                    </div>
                    {hasChoice && selectedVal === null && (
                      <Check className="w-4 h-4 text-[#B06000] shrink-0" />
                    )}
                  </button>
                </div>
              </div>
            );
          })}
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 border-t border-[#EEF2F6] bg-white flex items-center gap-2.5">
          <button
            type="button"
            onClick={onDismiss}
            className="px-4 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-xs font-semibold hover:bg-[#F8FAFD] transition"
          >
            {t(uiLang, "choiceModalVoiceInstead")}
          </button>
          <button
            type="submit"
            disabled={!allResolved || busy}
            className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {busy ? t(uiLang, "processing") : t(uiLang, "choiceModalSubmit")}
          </button>
        </div>
      </form>
    </div>
  );
};
