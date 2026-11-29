import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Mic,
  MicOff,
  Pencil,
  QrCode,
  Send,
  Sparkles,
  Trash2,
  Undo2,
  UserPlus,
  XCircle,
} from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { api } from "../api";
import { AddToCreditModal } from "../components/AddToCreditModal";
import { ChoiceResolutionModal } from "../components/ChoiceResolutionModal";
import {
  extractWavMeta,
  formatAudioTime,
  VoiceMessageBubble,
} from "../components/VoiceMessageBubble";
import { t } from "../i18n";
import type {
  AgentMode,
  CommittedTransaction,
  DraftLine,
  LearnedAlias,
  OpenQuestion,
  PendingManageConfirmation,
  Shop,
  TurnResponse,
  UiLang,
} from "../types";
import { WavRecorder } from "../utils/audioRecorder";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  transcript?: string;
  audioUrl?: string;
  audioDuration?: number;
  waveform?: number[];
  pending?: boolean;
  questions?: OpenQuestion[];
  manageCard?: PendingManageConfirmation | null;
}

interface Props {
  shop: Shop;
  uiLang: UiLang;
  mode: AgentMode;
  onModeChange: (mode: AgentMode) => void;
  newBillSignal?: number;
  onBillCommitted?: () => void;
}

export const MainChatScreen: React.FC<Props> = ({
  shop,
  uiLang,
  mode,
  onModeChange,
  newBillSignal = 0,
  onBillCommitted,
}) => {
  const [sessionId, setSessionId] = useState<string>(() => `s-${Date.now()}`);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draftLines, setDraftLines] = useState<DraftLine[]>([]);
  const [openQuestions, setOpenQuestions] = useState<OpenQuestion[]>([]);
  const [choiceModalDismissed, setChoiceModalDismissed] = useState(false);
  const [totalAmount, setTotalAmount] = useState<number>(0);

  const choiceQuestions = openQuestions.filter((q) => q.kind === "choice");

  const [textInput, setTextInput] = useState("");
  const [recording, setRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editingLineId, setEditingLineId] = useState<string | null>(null);
  const [editQty, setEditQty] = useState<string>("");
  const [editPrice, setEditPrice] = useState<string>("");

  const [committedTx, setCommittedTx] = useState<CommittedTransaction | null>(null);
  const [showCreditModal, setShowCreditModal] = useState(false);
  const [creditSuggestedName, setCreditSuggestedName] = useState("");
  const [learnedToast, setLearnedToast] = useState<LearnedAlias[]>([]);

  const recorderRef = useRef<WavRecorder | null>(null);
  const feedEndRef = useRef<HTMLDivElement | null>(null);
  const audioUrlsRef = useRef<string[]>([]);
  const initialSignalRef = useRef<number>(newBillSignal);

  const revokeAllAudioUrls = () => {
    for (const url of audioUrlsRef.current) {
      URL.revokeObjectURL(url);
    }
    audioUrlsRef.current = [];
  };

  useEffect(() => {
    return () => {
      revokeAllAudioUrls();
    };
  }, []);

  useEffect(() => {
    if (!recording) {
      setRecordingSeconds(0);
      return;
    }
    const timer = window.setInterval(() => {
      setRecordingSeconds((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [recording]);

  useEffect(() => {
    if (newBillSignal !== initialSignalRef.current) {
      initialSignalRef.current = newBillSignal;
      revokeAllAudioUrls();
      setCommittedTx(null);
      setShowCreditModal(false);
      setCreditSuggestedName("");
      setMessages([]);
      setDraftLines([]);
      setOpenQuestions([]);
      setTotalAmount(0);
      setLearnedToast([]);
      setEditingLineId(null);
      setError(null);
      setSessionId(`s-${Date.now()}`);
    }
  }, [newBillSignal]);

  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, draftLines, committedTx]);

  useEffect(() => {
    api
      .getSession(mode, sessionId)
      .then((s) => {
        if (mode === "new_bill") {
          setDraftLines(s.draft_lines || []);
          setOpenQuestions(s.open_questions || []);
          setTotalAmount(s.total_amount || 0);
        }
      })
      .catch(() => {
        // ignore initial session check errors
      });
  }, [mode, sessionId]);

  const applyTurnResponse = (
    res: TurnResponse,
    userLabel?: string,
    skipUserBubble = false
  ) => {
    if (!skipUserBubble && (userLabel || res.transcript)) {
      setMessages((prev) => [
        ...prev,
        {
          id: `u-${Date.now()}`,
          role: "user",
          text: res.transcript || userLabel || "",
        },
      ]);
    }

    setMessages((prev) => [
      ...prev,
      {
        id: `a-${Date.now() + 1}`,
        role: "assistant",
        text: res.reply,
        questions: res.open_questions,
        manageCard: res.manage_response?.pending_confirmation ?? null,
      },
    ]);

    if (mode === "new_bill") {
      setDraftLines(res.draft_lines || []);
      const nextQuestions = res.open_questions || [];
      setOpenQuestions(nextQuestions);
      if (nextQuestions.some((q) => q.kind === "choice")) {
        setChoiceModalDismissed(false);
      }
      setTotalAmount(res.total_amount || 0);

      if (res.phase === "drafting" || res.phase === "awaiting_answer" || res.phase === "ready") {
        // Starting or editing a new bill clears any previous committed bill card
        setCommittedTx(null);
        setShowCreditModal(false);
        setCreditSuggestedName("");
      }
      if (res.phase === "paid") {
        setCommittedTx(null);
        setShowCreditModal(false);
        setCreditSuggestedName("");
        onBillCommitted?.();
      }
      if (res.phase === "awaiting_credit_customer") {
        const creditQ = nextQuestions.find((q) => q.kind === "credit_customer");
        setCreditSuggestedName(creditQ?.spoken || "");
        setShowCreditModal(true);
      }
      if (res.phase === "credit_assigned") {
        setShowCreditModal(false);
        setCreditSuggestedName("");
      }
    }

    if (res.committed_transaction) {
      setCommittedTx(res.committed_transaction);
      onBillCommitted?.();
    }
    if (res.learned_aliases && res.learned_aliases.length > 0) {
      setLearnedToast(res.learned_aliases);
    }
  };

  const handleSendText = async (textOverride?: string) => {
    const payload = (textOverride ?? textInput).trim();
    if (!payload || busy) return;
    setError(null);
    setBusy(true);
    if (!textOverride) setTextInput("");
    try {
      const res = await api.sendTurnJson({ session_id: sessionId, mode, text: payload });
      applyTurnResponse(res, payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleMic = async () => {
    if (busy) return;
    setError(null);
    if (!recording) {
      try {
        const rec = new WavRecorder();
        await rec.start();
        recorderRef.current = rec;
        setRecording(true);
      } catch (err) {
        setError(
          err instanceof Error
            ? `Mic error: ${err.message}`
            : "Microphone permission denied"
        );
      }
      return;
    }

    setRecording(false);
    setBusy(true);
    let voiceMsgId: string | null = null;
    try {
      const blob = await recorderRef.current!.stop();
      const audioUrl = URL.createObjectURL(blob);
      audioUrlsRef.current.push(audioUrl);
      const { durationSec, waveform } = await extractWavMeta(blob);

      voiceMsgId = `u-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        {
          id: voiceMsgId!,
          role: "user",
          text: "",
          audioUrl,
          audioDuration: durationSec,
          waveform,
          pending: true,
        },
      ]);

      const res = await api.sendAudioTurn({
        session_id: sessionId,
        mode,
        audioBlob: blob,
      });

      setMessages((prev) =>
        prev.map((m) =>
          m.id === voiceMsgId
            ? {
                ...m,
                pending: false,
                transcript: res.transcript || "",
              }
            : m
        )
      );

      applyTurnResponse(res, undefined, true);
    } catch (err) {
      if (voiceMsgId) {
        setMessages((prev) =>
          prev.map((m) => (m.id === voiceMsgId ? { ...m, pending: false } : m))
        );
      }
      setError(err instanceof Error ? err.message : "Voice upload failed");
    } finally {
      setBusy(false);
    }
  };

  const handleUiAction = async (action: "confirm" | "cancel" | "bill_pay") => {
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      const res = await api.sendTurnJson({
        session_id: sessionId,
        mode: "new_bill",
        ui_action: action,
      });
      if (action === "bill_pay") {
        onBillCommitted?.();
        resetForNewBill();
      } else {
        applyTurnResponse(res, undefined, true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAssignCredit = async (payload: {
    customer_id?: number;
    customer_name?: string;
  }) => {
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      const res = await api.sendTurnJson({
        session_id: sessionId,
        mode: "new_bill",
        ui_credit: payload,
      });
      setShowCreditModal(false);
      applyTurnResponse(res, undefined, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add credit");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitUiChoices = async (
    choices: Array<{ line_id: string; item_id: number | null }>
  ) => {
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      const res = await api.sendTurnJson({
        session_id: sessionId,
        mode: "new_bill",
        ui_choices: choices,
      });
      applyTurnResponse(res, undefined, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply item choices");
    } finally {
      setBusy(false);
    }
  };

  const handleManageDecision = async (actionId: string, approve: boolean) => {
    setBusy(true);
    setError(null);
    try {
      if (approve) {
        await api.confirmManageAction(actionId);
        setMessages((prev) => [
          ...prev,
          { id: `m-${Date.now()}`, role: "assistant", text: "✅ Updated successfully." },
        ]);
      } else {
        await api.cancelManageAction(actionId);
        setMessages((prev) => [
          ...prev,
          { id: `m-${Date.now()}`, role: "assistant", text: "Cancelled." },
        ]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    } finally {
      setBusy(false);
    }
  };

  const handleUndoLearned = async (alias: LearnedAlias) => {
    try {
      await api.removeAlias(alias.id);
      setLearnedToast((prev) => prev.filter((a) => a.id !== alias.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Undo failed");
    }
  };

  const resetForNewBill = () => {
    revokeAllAudioUrls();
    setCommittedTx(null);
    setShowCreditModal(false);
    setCreditSuggestedName("");
    setMessages([]);
    setDraftLines([]);
    setOpenQuestions([]);
    setTotalAmount(0);
    setSessionId(`s-${Date.now()}`);
  };

  const hasUnresolved = draftLines.some((ln) => ln.status !== "resolved");
  const canConfirm = draftLines.length > 0 && !hasUnresolved && !busy;
  const isEmptyHero =
    messages.length === 0 && draftLines.length === 0 && !committedTx;

  const upiUri =
    committedTx && shop.upi_id
      ? `upi://pay?pa=${encodeURIComponent(shop.upi_id)}&pn=${encodeURIComponent(
          shop.name
        )}&am=${committedTx.total_amount.toFixed(2)}&cu=INR`
      : "";

  const quickExamples =
    mode === "new_bill"
      ? ["1 kg chana dal aur aadha kilo cheeni", "2 Maggi 70g aur 1L doodh"]
      : ["sales summary", "update price of Sugar to 48"];

  return (
    <div className="flex flex-col h-full w-full pb-4">
      {/* Learned Alias Toast */}
      {learnedToast.length > 0 && (
        <div className="max-w-3xl mx-auto w-full px-3 sm:px-6 mb-2">
          <div className="px-4 py-2.5 rounded-2xl bg-[#E6F4EA] border border-[#CEEAD6] flex items-center justify-between gap-2 text-xs text-[#137333] shadow-xs">
            <span>
              {t(uiLang, "learnedPrefix")}:{" "}
              <strong>{learnedToast.map((a) => a.transliterated || a.spoken).join(", ")}</strong>
            </span>
            <div className="flex items-center gap-2">
              {learnedToast.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => handleUndoLearned(a)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-white border border-[#CEEAD6] font-semibold hover:bg-[#F1F8F3] transition"
                >
                  <Undo2 className="w-3 h-3" />
                  {t(uiLang, "undo")}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Main Content: Either Gemini Hero OR Conversation + Draft Stream */}
      {isEmptyHero ? (
        <div className="flex-1 flex flex-col items-center justify-center text-center max-w-3xl mx-auto w-full px-4 sm:px-6 py-6">
          {/* Compact Mode Switcher Pill */}
          <div className="mb-7 inline-flex bg-white/80 backdrop-blur-sm p-1 rounded-full border border-[#DCE3EE] shadow-2xs">
            {(["new_bill", "manage"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => onModeChange(m)}
                className={`px-4 py-1.5 rounded-full text-xs font-semibold transition ${
                  mode === m
                    ? "bg-[#D3E3FD] text-[#041E49] shadow-2xs"
                    : "text-[#5F6368] hover:text-[#1F2937]"
                }`}
              >
                {t(uiLang, m === "new_bill" ? "newBill" : "manage")}
              </button>
            ))}
          </div>

          <h1 className="text-2xl sm:text-[36px] font-medium tracking-tight text-[#1F2937] leading-snug max-w-xl">
            {mode === "new_bill"
              ? t(uiLang, "heroBillPrompt")
              : t(uiLang, "heroManagePrompt")}
          </h1>

          {/* Signature 3D Glossy Blue Sphere Mic Button */}
          <div className="mt-9 flex flex-col items-center">
            <button
              type="button"
              disabled={busy}
              onClick={handleToggleMic}
              aria-label={
                busy
                  ? t(uiLang, "processing")
                  : recording
                  ? t(uiLang, "tapToStop")
                  : t(uiLang, "tapToSpeak")
              }
              className={`w-[84px] h-[84px] sm:w-[92px] sm:h-[92px] rounded-full flex items-center justify-center text-white transition-all duration-200 active:scale-95 disabled:opacity-60 ${
                recording
                  ? "gemini-mic-orb-recording animate-pulse"
                  : "gemini-mic-orb"
              }`}
            >
              {recording ? (
                <MicOff className="w-8 h-8 sm:w-9 sm:h-9 drop-shadow-xs" />
              ) : (
                <Mic className="w-8 h-8 sm:w-9 sm:h-9 drop-shadow-xs" />
              )}
            </button>
            <span className="mt-3.5 text-xs font-medium text-[#5F6368] tabular-nums">
              {busy
                ? t(uiLang, "processing")
                : recording
                ? `${formatAudioTime(recordingSeconds)} • ${t(uiLang, "tapToStop")}`
                : t(uiLang, "tapToSpeak")}
            </span>
          </div>

          {/* Subtle Quick Prompt Chips */}
          <div className="mt-7 flex flex-wrap items-center justify-center gap-2 max-w-lg">
            {quickExamples.map((sample) => (
              <button
                key={sample}
                type="button"
                disabled={busy}
                onClick={() => handleSendText(sample)}
                className="px-3.5 py-1.5 rounded-full bg-white/75 hover:bg-white border border-[#DCE3EE] text-xs text-[#444746] hover:text-[#0B57D0] shadow-2xs transition"
              >
                “{sample}”
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="flex-1 w-full overflow-y-auto py-3">
          <div className="max-w-3xl mx-auto px-3 sm:px-6 space-y-3.5">
          {/* Active Mode Pill Header */}
          <div className="flex items-center justify-center pb-1">
            <div className="inline-flex bg-white/85 backdrop-blur-xs p-1 rounded-full border border-[#DCE3EE] shadow-2xs">
              {(["new_bill", "manage"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => onModeChange(m)}
                  className={`px-4 py-1 rounded-full text-xs font-semibold transition ${
                    mode === m
                      ? "bg-[#D3E3FD] text-[#041E49]"
                      : "text-[#5F6368] hover:text-[#1F2937]"
                  }`}
                >
                  {t(uiLang, m === "new_bill" ? "newBill" : "manage")}
                </button>
              ))}
            </div>
          </div>

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex flex-col ${
                msg.role === "user" ? "items-end" : "items-start"
              }`}
            >
              <div
                className={`max-w-[88%] sm:max-w-[80%] px-4 py-3 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-[#E8F0FE] text-[#041E49] rounded-3xl rounded-br-md font-medium shadow-2xs"
                    : "bg-white/95 backdrop-blur-xs border border-[#E2E8F0] text-[#1F2937] rounded-3xl rounded-bl-md shadow-xs"
                }`}
              >
                {msg.role === "assistant" && (
                  <div className="flex items-center gap-1.5 mb-1 text-[11px] font-semibold text-[#0B57D0]">
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>{t(uiLang, "appTitle")}</span>
                  </div>
                )}
                {msg.audioUrl ? (
                  <VoiceMessageBubble
                    id={msg.id}
                    audioUrl={msg.audioUrl}
                    durationSec={msg.audioDuration}
                    waveform={msg.waveform}
                    transcript={msg.transcript}
                    pending={msg.pending}
                  />
                ) : (
                  <p className="whitespace-pre-wrap">{msg.text}</p>
                )}

                {/* Non-choice question chips */}
                {(() => {
                  const chipQuestions = (msg.questions || []).filter((q) => q.kind !== "choice");
                  if (chipQuestions.length === 0) return null;
                  return (
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {chipQuestions.map((q) => (
                        <React.Fragment key={q.line_id}>
                          {q.kind === "basis" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleSendText(`${q.inline_price ?? ""} per unit`)}
                                className="px-3 py-1 rounded-full bg-[#E8F0FE] hover:bg-[#D3E3FD] text-[#0B57D0] border border-[#C2D7FA] text-xs font-medium transition"
                              >
                                {t(uiLang, "perUnitChip")}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleSendText(`${q.inline_price ?? ""} total`)}
                                className="px-3 py-1 rounded-full bg-[#E8F0FE] hover:bg-[#D3E3FD] text-[#0B57D0] border border-[#C2D7FA] text-xs font-medium transition"
                              >
                                {t(uiLang, "totalChip")}
                              </button>
                            </>
                          )}
                          {q.kind === "inventory_price_sync" && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleSendText("update inventory")}
                                className="px-3 py-1 rounded-full bg-[#E8F0FE] hover:bg-[#D3E3FD] text-[#0B57D0] border border-[#C2D7FA] text-xs font-medium transition"
                              >
                                {t(uiLang, "updateInvAndBillChip")}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleSendText("only this bill")}
                                className="px-3 py-1 rounded-full bg-[#F1F5F9] hover:bg-[#E2E8F0] text-[#3C4043] border border-[#CBD5E1] text-xs font-medium transition"
                              >
                                {t(uiLang, "onlyThisBillChip")}
                              </button>
                            </>
                          )}
                          {q.kind === "whole_qty" && (
                            <>
                              {[1, 2, 3].map((n) => (
                                <button
                                  key={n}
                                  type="button"
                                  onClick={() => handleSendText(String(n))}
                                  className="px-3 py-1 rounded-full bg-[#E8F0FE] hover:bg-[#D3E3FD] text-[#0B57D0] border border-[#C2D7FA] text-xs font-medium transition"
                                >
                                  {n} {q.unit}
                                </button>
                              ))}
                            </>
                          )}
                          {q.kind === "confirm_fallback" && (
                            <button
                              type="button"
                              onClick={() => handleSendText(`remove ${q.spoken}`)}
                              className="px-3 py-1 rounded-full bg-red-50 hover:bg-red-100 text-red-700 border border-red-200 text-xs font-medium transition"
                            >
                              {t(uiLang, "removeChip")}
                            </button>
                          )}
                          {q.kind === "credit_customer" && (
                            <>
                              {q.candidates.slice(0, 4).map((cand) => (
                                <button
                                  key={cand.id}
                                  type="button"
                                  onClick={() => handleAssignCredit({ customer_id: cand.id })}
                                  className="px-3 py-1 rounded-full bg-[#E8F0FE] hover:bg-[#D3E3FD] text-[#0B57D0] border border-[#C2D7FA] text-xs font-medium transition"
                                >
                                  {cand.name}
                                </button>
                              ))}
                              <button
                                type="button"
                                onClick={() => {
                                  setCreditSuggestedName(q.spoken || "");
                                  setShowCreditModal(true);
                                }}
                                className="px-3 py-1 rounded-full bg-[#FEF7E0] hover:bg-[#FDEFC7] text-[#B06000] border border-[#FDE293] text-xs font-semibold transition"
                              >
                                {t(uiLang, "addToCreditBtn")}
                              </button>
                            </>
                          )}
                        </React.Fragment>
                      ))}
                    </div>
                  );
                })()}

                {/* Manage Agent Confirm Card */}
                {msg.manageCard && (
                  <div className="mt-3 p-3.5 rounded-2xl bg-[#FEF7E0] border border-[#FDE293] space-y-2.5">
                    <p className="text-xs font-semibold text-[#7A4F01]">
                      {msg.manageCard.summary}
                    </p>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleManageDecision(msg.manageCard!.action_id, true)}
                        className="px-4 py-1.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
                      >
                        {t(uiLang, "confirm")}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleManageDecision(msg.manageCard!.action_id, false)}
                        className="px-4 py-1.5 rounded-full bg-white border border-[#FDE293] text-[#7A4F01] text-xs font-semibold hover:bg-amber-50 transition"
                      >
                        {t(uiLang, "cancel")}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          ))}

          {/* Draft Bill Card */}
          {mode === "new_bill" && draftLines.length > 0 && (
            <div className="bg-white/95 backdrop-blur-md rounded-3xl border border-[#DCE3EE] shadow-[0_6px_28px_rgba(15,23,42,0.06)] p-4 sm:p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-[#1F2937]">{t(uiLang, "draftBill")}</h3>
                <span className="px-3 py-1 rounded-full bg-[#E8F0FE] text-sm font-extrabold text-[#0B57D0]">
                  {t(uiLang, "total")}: ₹{totalAmount.toFixed(2)}
                </span>
              </div>

              <div className="divide-y divide-[#F1F5F9]">
                {draftLines.map((ln) => {
                  const isEditing = editingLineId === ln.line_id;
                  return (
                    <div key={ln.line_id} className="py-2.5 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingLineId(isEditing ? null : ln.line_id);
                            setEditQty(String(ln.qty));
                            setEditPrice(ln.unit_price !== null ? String(ln.unit_price) : "");
                          }}
                          className="text-left flex-1 group"
                        >
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="text-sm font-semibold text-[#1F2937]">
                              {ln.item_name || ln.transliterated || ln.spoken}
                            </span>
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-[#F0F4F9] text-[#5F6368] font-medium uppercase">
                              {ln.category}
                            </span>
                            <Pencil className="w-3 h-3 text-[#747775] opacity-0 group-hover:opacity-100 transition" />
                            <span
                              className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                                ln.status === "resolved"
                                  ? "bg-[#E6F4EA] text-[#137333]"
                                  : "bg-[#FEF7E0] text-[#B06000]"
                              }`}
                            >
                              {t(
                                uiLang,
                                ln.status === "resolved" ? "resolvedTag" : "unresolvedTag"
                              )}
                            </span>
                          </div>
                          <p className="text-xs text-[#5F6368] mt-0.5">
                            {ln.qty} {ln.unit}
                            {ln.unit_price !== null ? ` × ₹${ln.unit_price}` : ""}
                          </p>
                        </button>
                        <span className="text-sm font-bold text-[#1F2937]">
                          {ln.line_total !== null ? `₹${ln.line_total.toFixed(2)}` : "—"}
                        </span>
                      </div>

                      {isEditing && (
                        <div className="flex flex-wrap items-center gap-2 bg-[#F8FAFD] border border-[#E2E8F0] p-2.5 rounded-2xl">
                          <label className="flex items-center gap-1 text-[11px] text-[#5F6368]">
                            <span>Qty</span>
                            <input
                              type="number"
                              step={ln.category === "loose" ? "0.25" : "1"}
                              min={ln.category === "loose" ? "0.05" : "1"}
                              value={editQty}
                              onChange={(e) => setEditQty(e.target.value)}
                              className="w-20 px-2.5 py-1 border border-[#CBD5E1] rounded-lg text-xs bg-white focus:ring-2 focus:ring-[#1A73E8] outline-none"
                            />
                          </label>
                          <button
                            type="button"
                            onClick={() => {
                              const targetName = ln.item_name || ln.transliterated;
                              setEditingLineId(null);
                              handleSendText(`change qty of ${targetName} to ${editQty}`);
                            }}
                            className="px-3 py-1 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
                          >
                            {t(uiLang, "saveLine")} Qty
                          </button>
                          <label className="flex items-center gap-1 text-[11px] text-[#5F6368]">
                            <span>₹</span>
                            <input
                              type="number"
                              step="1"
                              min="0.5"
                              value={editPrice}
                              onChange={(e) => setEditPrice(e.target.value)}
                              className="w-20 px-2.5 py-1 border border-[#CBD5E1] rounded-lg text-xs bg-white focus:ring-2 focus:ring-[#1A73E8] outline-none"
                            />
                          </label>
                          <button
                            type="button"
                            disabled={!editPrice || Number(editPrice) <= 0}
                            onClick={() => {
                              const targetName = ln.item_name || ln.transliterated;
                              setEditingLineId(null);
                              handleSendText(`change price of ${targetName} to ${editPrice}`);
                            }}
                            className="px-3 py-1 rounded-full bg-[#1F2937] text-white text-xs font-semibold disabled:opacity-40 transition"
                          >
                            {t(uiLang, "saveLine")} ₹
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const targetName = ln.item_name || ln.transliterated;
                              setEditingLineId(null);
                              handleSendText(`remove ${targetName}`);
                            }}
                            className="ml-auto px-2.5 py-1 rounded-full bg-red-50 hover:bg-red-100 text-red-600 text-xs font-semibold inline-flex items-center gap-1 transition"
                          >
                            <Trash2 className="w-3 h-3" />
                            {t(uiLang, "removeChip")}
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              <div className="flex gap-2.5 pt-1">
                <button
                  type="button"
                  disabled={!canConfirm}
                  onClick={() => handleUiAction("confirm")}
                  className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold inline-flex items-center justify-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed transition shadow-xs"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  {t(uiLang, "confirm")}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleUiAction("cancel")}
                  className="px-5 py-2.5 rounded-full border border-[#DCE3EE] bg-white hover:bg-[#F8FAFD] text-[#3C4043] text-sm font-semibold inline-flex items-center gap-1.5 transition"
                >
                  <XCircle className="w-4 h-4" />
                  {t(uiLang, "cancel")}
                </button>
              </div>
            </div>
          )}

          {/* Post-Commit: Payment QR + Bill Pay / Add to Credit */}
          {committedTx && (
            <div className="bg-white/95 backdrop-blur-md rounded-3xl border-2 border-[#A8C7FA] p-5 text-center space-y-3 shadow-[0_8px_30px_rgba(26,115,232,0.1)]">
              <div className="flex items-center justify-center gap-2 text-[#0B57D0] font-bold text-sm">
                <QrCode className="w-5 h-5" />
                <span>
                  {t(uiLang, "upiTitle")} ({t(uiLang, "billNo")} #{committedTx.id})
                </span>
              </div>
              <p className="text-3xl font-extrabold text-[#1F2937]">
                ₹{committedTx.total_amount.toFixed(2)}
              </p>

              {committedTx.payment_status === "credit" ? (
                <div className="space-y-3">
                  <div className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-[#FEF7E0] border border-[#FDE293] text-[#B06000] text-xs font-bold">
                    <UserPlus className="w-3.5 h-3.5" />
                    <span>
                      {t(uiLang, "addedToCreditBadge")}
                      {committedTx.customer_name ? `: ${committedTx.customer_name}` : ""}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={resetForNewBill}
                    className="w-full py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
                  >
                    {t(uiLang, "newBillBtn")}
                  </button>
                </div>
              ) : (
                <>
                  {upiUri ? (
                    <div className="flex flex-col items-center gap-1.5">
                      <div className="p-3.5 bg-white rounded-2xl border border-[#E2E8F0] shadow-xs inline-block">
                        <QRCodeSVG value={upiUri} size={152} />
                      </div>
                      <p className="text-xs text-[#5F6368] font-mono">{shop.upi_id}</p>
                    </div>
                  ) : (
                    <p className="text-xs text-[#B06000] bg-[#FEF7E0] px-3 py-2 rounded-xl">
                      {t(uiLang, "noUpiConfigured")}
                    </p>
                  )}
                  <div className="flex flex-col sm:flex-row gap-2.5 pt-1">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleUiAction("bill_pay")}
                      className="flex-1 py-2.5 px-4 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 disabled:opacity-40 transition"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      {t(uiLang, "billPayBtn")}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        setCreditSuggestedName("");
                        setShowCreditModal(true);
                      }}
                      className="flex-1 py-2.5 px-4 rounded-full bg-[#FEF7E0] hover:bg-[#FDEFC7] text-[#7A4F01] border border-[#FDE293] text-xs font-semibold inline-flex items-center justify-center gap-1.5 disabled:opacity-40 transition"
                    >
                      <UserPlus className="w-4 h-4" />
                      {t(uiLang, "addToCreditBtn")}
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {busy && (
            <div className="flex flex-col items-start">
              <div className="px-4 py-3 rounded-3xl rounded-bl-md bg-white/90 border border-[#E2E8F0] text-xs font-medium text-[#5F6368] shadow-xs inline-flex items-center gap-2">
                <Sparkles className="w-3.5 h-3.5 text-[#0B57D0] animate-pulse" />
                <span>{t(uiLang, "processing")}</span>
              </div>
            </div>
          )}

          <div ref={feedEndRef} />
          </div>
        </div>
      )}

      {/* Bottom Floating Gemini Composer */}
      <div className="max-w-3xl mx-auto w-full px-3 sm:px-6 pt-2 space-y-2">
        {mode === "new_bill" && choiceQuestions.length > 0 && choiceModalDismissed && (
          <button
            type="button"
            onClick={() => setChoiceModalDismissed(false)}
            className="w-full py-2 px-4 rounded-full bg-[#FEF7E0] hover:bg-[#FDEFC7] border border-[#FDE293] text-[#7A4F01] text-xs font-semibold flex items-center justify-center gap-1.5 shadow-2xs transition"
          >
            {t(uiLang, "openItemPicker")} ({choiceQuestions.length})
          </button>
        )}

        {error && (
          <p className="text-xs text-red-700 bg-red-50 border border-red-200 px-3.5 py-2 rounded-2xl">
            {error}
          </p>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSendText();
          }}
          className="flex items-center gap-2 bg-white/95 backdrop-blur-md border border-[#DFE3EB] rounded-[28px] pl-4 pr-2 py-1.5 shadow-[0_4px_24px_rgba(15,23,42,0.06)] focus-within:border-[#A8C7FA] focus-within:ring-2 focus-within:ring-[#D3E3FD]/60 transition"
        >
          <input
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            placeholder={t(
              uiLang,
              mode === "new_bill" ? "textPlaceholderNewBill" : "textPlaceholderManage"
            )}
            className="flex-1 bg-transparent py-2 text-sm text-[#1F2937] placeholder:text-[#747775] outline-none"
          />

          {!isEmptyHero && recording && (
            <span className="px-2.5 py-1 rounded-full bg-red-50 text-red-600 text-xs font-semibold tabular-nums shrink-0 animate-pulse">
              {formatAudioTime(recordingSeconds)}
            </span>
          )}

          {!isEmptyHero && (
            <button
              type="button"
              disabled={busy}
              onClick={handleToggleMic}
              title={
                busy
                  ? t(uiLang, "processing")
                  : recording
                  ? t(uiLang, "tapToStop")
                  : t(uiLang, "tapToSpeak")
              }
              aria-label={
                busy
                  ? t(uiLang, "processing")
                  : recording
                  ? t(uiLang, "tapToStop")
                  : t(uiLang, "tapToSpeak")
              }
              className={`w-10 h-10 rounded-full flex items-center justify-center text-white shrink-0 transition active:scale-95 disabled:opacity-50 ${
                recording
                  ? "gemini-mic-orb-recording animate-pulse"
                  : "gemini-mic-orb"
              }`}
            >
              {recording ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>
          )}

          <button
            type="submit"
            disabled={busy || !textInput.trim()}
            aria-label={t(uiLang, "send")}
            className="w-10 h-10 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white flex items-center justify-center shrink-0 disabled:opacity-35 disabled:cursor-not-allowed transition"
          >
            <Send className="w-4 h-4" />
          </button>
        </form>
      </div>

      {mode === "new_bill" && choiceQuestions.length > 0 && !choiceModalDismissed && (
        <ChoiceResolutionModal
          questions={choiceQuestions}
          uiLang={uiLang}
          busy={busy}
          onSubmit={handleSubmitUiChoices}
          onDismiss={() => setChoiceModalDismissed(true)}
        />
      )}

      <AddToCreditModal
        open={showCreditModal}
        transaction={committedTx}
        uiLang={uiLang}
        busy={busy}
        suggestedName={creditSuggestedName}
        onSelectCustomer={handleAssignCredit}
        onClose={() => setShowCreditModal(false)}
      />
    </div>
  );
};
