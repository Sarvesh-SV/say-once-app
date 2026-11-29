import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

export interface SelectOption {
  value: string;
  label: string;
}

interface Props {
  value: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  ariaLabel?: string;
  variant?: "field" | "pill" | "compact";
  className?: string;
}

export const GeminiSelect: React.FC<Props> = ({
  value,
  onChange,
  options,
  placeholder = "Select...",
  disabled = false,
  ariaLabel,
  variant = "field",
  className = "",
}) => {
  const [open, setOpen] = useState(false);
  const [menuPos, setMenuPos] = useState<{
    top: number;
    left: number;
    width: number;
    openUp: boolean;
  } | null>(null);

  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const selectedOption = options.find((opt) => opt.value === value);

  const updatePosition = () => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const estimatedHeight = Math.min(options.length * 36 + 16, 260);
    const spaceBelow = window.innerHeight - rect.bottom;
    const openUp = spaceBelow < estimatedHeight + 12 && rect.top > estimatedHeight + 12;
    const width = Math.max(rect.width, variant === "pill" ? 136 : rect.width);
    const left = Math.min(rect.left, window.innerWidth - width - 12);

    setMenuPos({
      top: openUp ? rect.top - 6 : rect.bottom + 6,
      left: Math.max(12, left),
      width,
      openUp,
    });
  };

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, options.length]);

  useEffect(() => {
    if (!open) return;

    const handleOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        triggerRef.current?.contains(target) ||
        menuRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };

    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    const handleScrollOrResize = () => updatePosition();

    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    window.addEventListener("resize", handleScrollOrResize);
    window.addEventListener("scroll", handleScrollOrResize, true);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
      window.removeEventListener("resize", handleScrollOrResize);
      window.removeEventListener("scroll", handleScrollOrResize, true);
    };
  }, [open]);

  const triggerStyles =
    variant === "pill"
      ? "px-3 py-1 rounded-full border border-[#DCE3EE] bg-white text-xs font-medium gap-1.5"
      : variant === "compact"
      ? "w-full px-3 py-2 rounded-xl border border-[#DCE3EE] bg-white text-xs font-medium gap-2"
      : "w-full px-3.5 py-2.5 rounded-2xl border border-[#DCE3EE] bg-white text-sm gap-2";

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => {
          if (!disabled) setOpen((prev) => !prev);
        }}
        className={`inline-flex items-center justify-between text-left transition outline-none ${triggerStyles} ${
          disabled
            ? "bg-[#F8FAFD] text-[#747775] cursor-not-allowed opacity-80"
            : open
            ? "border-[#1A73E8] ring-2 ring-[#D3E3FD]/70 text-[#1F2937]"
            : "hover:border-[#A8C7FA] text-[#1F2937] focus:border-[#1A73E8] focus:ring-2 focus:ring-[#D3E3FD]/70"
        } ${className}`}
      >
        <span className={`truncate ${selectedOption ? "text-[#1F2937]" : "text-[#747775]"}`}>
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <ChevronDown
          className={`w-4 h-4 text-[#5F6368] shrink-0 transition-transform duration-150 ${
            open ? "rotate-180 text-[#0B57D0]" : ""
          }`}
        />
      </button>

      {open &&
        menuPos &&
        createPortal(
          <div
            ref={menuRef}
            role="listbox"
            style={{
              position: "fixed",
              top: menuPos.top,
              left: menuPos.left,
              width: menuPos.width,
              transform: menuPos.openUp ? "translateY(-100%)" : undefined,
            }}
            className="z-[100] max-h-64 overflow-y-auto rounded-2xl bg-white/95 backdrop-blur-md border border-[#DCE3EE] shadow-[0_12px_36px_rgba(15,23,42,0.14)] p-1.5 space-y-0.5"
          >
            {options.map((opt) => {
              const isSelected = opt.value === value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                    triggerRef.current?.focus();
                  }}
                  className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl text-left transition ${
                    variant === "pill" || variant === "compact" ? "text-xs" : "text-sm"
                  } ${
                    isSelected
                      ? "bg-[#E8F0FE] text-[#0B57D0] font-semibold"
                      : "text-[#1F2937] hover:bg-[#F0F4F9]"
                  }`}
                >
                  <span className="truncate">{opt.label}</span>
                  {isSelected && <Check className="w-3.5 h-3.5 text-[#0B57D0] shrink-0" />}
                </button>
              );
            })}
          </div>,
          document.body
        )}
    </>
  );
};
