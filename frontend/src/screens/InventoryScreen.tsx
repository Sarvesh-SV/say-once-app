import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Merge,
  Pencil,
  Plus,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { api } from "../api";
import { GeminiSelect } from "../components/GeminiSelect";
import { t } from "../i18n";
import type { InventoryItem, ItemCategory, SessionUser, UiLang } from "../types";

type FilterKind = "all" | "loose" | "packaged" | "counted" | "unpriced";

interface Props {
  user: SessionUser;
  uiLang: UiLang;
}

export const InventoryScreen: React.FC<Props> = ({ user, uiLang }) => {
  const [allItems, setAllItems] = useState<InventoryItem[]>([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<FilterKind>("all");
  const [msg, setMsg] = useState<{ text: string; isError?: boolean } | null>(null);

  // Add Item Modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState<ItemCategory | "">("");
  const [packSize, setPackSize] = useState("");
  const [unit, setUnit] = useState("kg");
  const [price, setPrice] = useState("");
  const [totalUnits, setTotalUnits] = useState("");
  const [availableUnits, setAvailableUnits] = useState("");

  // Edit Item / Set Price Modal
  const [editingItem, setEditingItem] = useState<InventoryItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editCategory, setEditCategory] = useState<ItemCategory>("loose");
  const [editPackSize, setEditPackSize] = useState("");
  const [editUnit, setEditUnit] = useState("kg");
  const [editPrice, setEditPrice] = useState("");
  const [editTotalUnits, setEditTotalUnits] = useState("");
  const [editUnitsSold, setEditUnitsSold] = useState("");
  const [editAvailableUnits, setEditAvailableUnits] = useState("");
  const [editAvailManual, setEditAvailManual] = useState(false);

  // Inline "+ alias" state per item
  const [aliasItemId, setAliasItemId] = useState<number | null>(null);
  const [aliasInput, setAliasInput] = useState("");

  // Merge & CSV
  const [showMergeModal, setShowMergeModal] = useState(false);
  const [csvText, setCsvText] = useState("");
  const [mergeSrc, setMergeSrc] = useState<number | "">("");
  const [mergeTgt, setMergeTgt] = useState<number | "">("");

  const load = async () => {
    const res = await api.listInventory();
    setAllItems(res.items);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const counts = useMemo(() => {
    let loose = 0;
    let packaged = 0;
    let counted = 0;
    let unpriced = 0;
    for (const it of allItems) {
      if (it.category === "loose") loose++;
      else if (it.category === "packaged") packaged++;
      else if (it.category === "counted") counted++;
      if (it.price <= 0) unpriced++;
    }
    return { all: allItems.length, loose, packaged, counted, unpriced };
  }, [allItems]);

  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allItems.filter((it) => {
      if (filter === "loose" && it.category !== "loose") return false;
      if (filter === "packaged" && it.category !== "packaged") return false;
      if (filter === "counted" && it.category !== "counted") return false;
      if (filter === "unpriced" && it.price > 0) return false;
      if (!q) return true;
      if (it.name.toLowerCase().includes(q)) return true;
      return it.aliases.some(
        (a) =>
          a.spoken.toLowerCase().includes(q) ||
          a.transliterated.toLowerCase().includes(q)
      );
    });
  }, [allItems, search, filter]);

  const openEditModal = (it: InventoryItem) => {
    const avail = it.available_units ?? it.stock;
    setEditingItem(it);
    setEditName(it.name);
    setEditCategory(it.category);
    setEditPackSize(it.pack_size || "");
    setEditUnit(it.unit);
    setEditPrice(it.price > 0 ? String(it.price) : "");
    setEditTotalUnits(it.total_units !== null ? String(it.total_units) : "");
    setEditUnitsSold(String(it.units_sold ?? 0));
    setEditAvailableUnits(avail !== null ? String(avail) : "");
    setEditAvailManual(false);
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!category) {
      setMsg({ text: t(uiLang, "selectCategory"), isError: true });
      return;
    }
    setMsg(null);
    try {
      const parsedTotal = totalUnits !== "" ? Number(totalUnits) : null;
      const parsedAvail = availableUnits !== "" ? Number(availableUnits) : null;
      await api.createItem({
        name,
        category,
        pack_size: category === "packaged" ? packSize : "",
        unit,
        price: Number(price || 0),
        stock: parsedAvail,
        total_units: parsedTotal,
        available_units: parsedAvail,
        aliases: [],
      });
      setName("");
      setCategory("");
      setPackSize("");
      setPrice("");
      setTotalUnits("");
      setAvailableUnits("");
      setShowAddModal(false);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to add item",
        isError: true,
      });
    }
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingItem) return;
    setMsg(null);
    try {
      const prevAvail = editingItem.available_units ?? editingItem.stock;
      const parsedTotal = editTotalUnits !== "" ? Number(editTotalUnits) : null;
      const parsedSold = editUnitsSold !== "" ? Number(editUnitsSold) : 0;
      const parsedAvail = editAvailableUnits !== "" ? Number(editAvailableUnits) : null;
      await api.updateItem(editingItem.id, {
        name: editName.trim(),
        category: editCategory,
        pack_size: editCategory === "packaged" ? editPackSize.trim() : "",
        unit: editUnit,
        price: Number(editPrice || 0),
        total_units: parsedTotal,
        clear_total_units: editTotalUnits === "" && editingItem.total_units !== null,
        units_sold: parsedSold,
        stock: parsedAvail,
        available_units: parsedAvail,
        clear_stock: editAvailableUnits === "" && prevAvail !== null,
        clear_available_units: editAvailableUnits === "" && prevAvail !== null,
      });
      setEditingItem(null);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Failed to update item",
        isError: true,
      });
    }
  };

  const handleAddAlias = async (itemId: number) => {
    const val = aliasInput.trim();
    if (!val) return;
    setMsg(null);
    try {
      await api.addAlias(itemId, val);
      setAliasInput("");
      setAliasItemId(null);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Could not add alias",
        isError: true,
      });
    }
  };

  const handleImportCsv = async () => {
    if (!csvText.trim()) return;
    setMsg(null);
    try {
      const res = await api.importCsv(csvText);
      setMsg({
        text: `Imported: +${res.created} created, ${res.updated} updated, +${res.aliases_added} aliases`,
      });
      setCsvText("");
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "CSV import failed",
        isError: true,
      });
    }
  };

  const handleMerge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mergeSrc || !mergeTgt || mergeSrc === mergeTgt) return;
    setMsg(null);
    try {
      await api.mergeItems(Number(mergeSrc), Number(mergeTgt));
      setMergeSrc("");
      setMergeTgt("");
      setShowMergeModal(false);
      await load();
    } catch (err) {
      setMsg({
        text: err instanceof Error ? err.message : "Merge failed",
        isError: true,
      });
    }
  };

  const unitOptions = [
    { value: "kg", label: "kg" },
    { value: "g", label: "g" },
    { value: "l", label: "l" },
    { value: "ml", label: "ml" },
    { value: "pack", label: "pack" },
    { value: "bottle", label: "bottle" },
    { value: "pcs", label: "pcs" },
    { value: "dozen", label: "dozen" },
    { value: "bunch", label: "bunch" },
  ];

  const renderCategorySelect = (it: InventoryItem) => (
    <GeminiSelect
      variant="pill"
      ariaLabel={`Category for ${it.name}`}
      value={it.category}
      onChange={async (val) => {
        const nextCat = val as ItemCategory;
        await api.updateItem(it.id, { category: nextCat });
        await load();
      }}
      options={[
        { value: "loose", label: t(uiLang, "catLoose") },
        { value: "packaged", label: t(uiLang, "catPackaged") },
        { value: "counted", label: t(uiLang, "catCounted") },
      ]}
    />
  );

  const formatStockQty = (val: number) => String(parseFloat(val.toFixed(3)));

  const formatStockUnit = (u: string, val?: number | null) => {
    if (u === "pack") return val === 1 ? "packet" : "packets";
    return u;
  };

  const renderStockSummary = (it: InventoryItem) => {
    const avail = it.available_units ?? it.stock;
    const soldVal = it.units_sold ?? 0;
    const totalVal = it.total_units;
    return (
      <button
        type="button"
        onClick={() => openEditModal(it)}
        className="w-full text-left rounded-2xl bg-[#F8FAFD] hover:bg-[#EDF2FA] border border-[#E6ECF5] px-3 py-2 transition"
      >
        <div className="grid grid-cols-3 gap-2 text-[11px]">
          <div>
            <div className="text-[#747775] font-medium">{t(uiLang, "totalUnits")}</div>
            <div className="font-semibold text-[#1F2937] tabular-nums">
              {totalVal !== null
                ? `${formatStockQty(totalVal)} ${formatStockUnit(it.unit, totalVal)}`
                : "—"}
            </div>
          </div>
          <div>
            <div className="text-[#747775] font-medium">{t(uiLang, "unitsSold")}</div>
            <div className="font-bold text-[#0B57D0] tabular-nums">
              {formatStockQty(soldVal)} {formatStockUnit(it.unit, soldVal)}
            </div>
          </div>
          <div>
            <div className="text-[#747775] font-medium">{t(uiLang, "availableUnits")}</div>
            <div
              className={`font-semibold tabular-nums ${
                avail === null
                  ? "text-[#1F2937]"
                  : avail <= 0
                  ? "text-[#B06000]"
                  : "text-[#137333]"
              }`}
            >
              {avail !== null
                ? `${formatStockQty(avail)} ${formatStockUnit(it.unit, avail)}`
                : "—"}
            </div>
          </div>
        </div>
      </button>
    );
  };

  const renderPriceCell = (it: InventoryItem) =>
    it.price > 0 ? (
      <button
        type="button"
        onClick={() => openEditModal(it)}
        className="text-sm font-semibold text-[#1F2937] hover:text-[#0B57D0] transition"
      >
        ₹{it.price} / {it.unit}
      </button>
    ) : (
      <button
        type="button"
        onClick={() => openEditModal(it)}
        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#FEF7E0] hover:bg-[#FDEFC7] text-[#B06000] border border-[#FDE293] text-xs font-semibold transition"
      >
        <AlertTriangle className="w-3.5 h-3.5 text-[#B06000]" />
        {t(uiLang, "setPriceBtn")}
      </button>
    );

  const renderAliasesBlock = (it: InventoryItem) => (
    <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
      {it.aliases.map((al) => {
        const displayAlias = al.transliterated || al.spoken;
        return (
          <span
            key={al.id}
            title={al.spoken && al.spoken !== displayAlias ? al.spoken : undefined}
            className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#F0F4F9] text-[#3C4043] text-xs border border-[#E1E6EE]"
          >
            <span>{displayAlias}</span>
            <button
              type="button"
              aria-label={`Remove alias ${displayAlias}`}
              onClick={async () => {
                await api.removeAlias(al.id);
                await load();
              }}
              className="text-[#747775] hover:text-red-600 transition"
            >
              <X className="w-3 h-3" />
            </button>
          </span>
        );
      })}
      {aliasItemId === it.id ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAddAlias(it.id);
          }}
          className="inline-flex items-center gap-1"
        >
          <input
            autoFocus
            value={aliasInput}
            onChange={(e) => setAliasInput(e.target.value)}
            placeholder="alias..."
            className="w-28 px-2.5 py-0.5 border border-[#1A73E8] rounded-full text-xs bg-white outline-none"
          />
          <button
            type="submit"
            className="px-2.5 py-0.5 rounded-full bg-[#1A73E8] text-white text-[11px] font-semibold"
          >
            Add
          </button>
          <button
            type="button"
            onClick={() => {
              setAliasItemId(null);
              setAliasInput("");
            }}
            className="text-[#747775] hover:text-[#1F2937]"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </form>
      ) : (
        <button
          type="button"
          onClick={() => {
            setAliasItemId(it.id);
            setAliasInput("");
          }}
          className="text-xs text-[#5F6368] hover:text-[#0B57D0] font-medium px-2 py-0.5 rounded-full hover:bg-[#E8F0FE] transition"
        >
          {t(uiLang, "addAliasBtn")}
        </button>
      )}
    </div>
  );

  return (
    <div className="p-3 sm:p-6 max-w-5xl mx-auto space-y-4">
      {/* Top Search + Merge Duplicate + Add Item Buttons */}
      <div className="flex flex-col sm:flex-row gap-2.5">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-[#747775] absolute left-4 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t(uiLang, "searchItems")}
            className="w-full pl-11 pr-4 py-2.5 bg-white/95 border border-[#DFE3EB] rounded-full text-sm shadow-2xs focus:ring-2 focus:ring-[#1A73E8] focus:border-[#1A73E8] outline-none"
          />
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {allItems.length >= 2 && (
            <button
              type="button"
              onClick={() => {
                setMergeSrc("");
                setMergeTgt("");
                setShowMergeModal(true);
              }}
              className="flex-1 sm:flex-initial px-4 py-2.5 rounded-full bg-white/95 hover:bg-[#E8F0FE] border border-[#DCE3EE] text-[#041E49] text-sm font-semibold inline-flex items-center justify-center gap-1.5 shadow-2xs transition"
            >
              <Merge className="w-4 h-4 text-[#0B57D0]" />
              <span>{t(uiLang, "mergeItems")}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setShowAddModal(true)}
            className="flex-1 sm:flex-initial px-5 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold inline-flex items-center justify-center gap-1.5 shadow-xs transition"
          >
            <Plus className="w-4 h-4" />
            <span>{t(uiLang, "addItem")}</span>
          </button>
        </div>
      </div>

      {/* Filter Pills */}
      <div className="flex items-center gap-2 overflow-x-auto pb-1">
        {(
          [
            { id: "all", label: `${t(uiLang, "filterAll")} (${counts.all})` },
            { id: "loose", label: `${t(uiLang, "catLoose")} (${counts.loose})` },
            { id: "packaged", label: `${t(uiLang, "catPackaged")} (${counts.packaged})` },
            { id: "counted", label: `${t(uiLang, "catCounted")} (${counts.counted})` },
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

        <button
          type="button"
          onClick={() => setFilter(filter === "unpriced" ? "all" : "unpriced")}
          className={`px-4 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap transition ${
            filter === "unpriced"
              ? "bg-[#B06000] text-white shadow-2xs"
              : "bg-[#FEF7E0] text-[#B06000] border border-[#FDE293] hover:bg-[#FDEFC7]"
          }`}
        >
          {t(uiLang, "filterUnpriced")} ({counts.unpriced})
        </button>
      </div>

      {msg && (
        <div
          className={`px-4 py-3 rounded-2xl text-xs font-medium ${
            msg.isError
              ? "bg-red-50 text-red-700 border border-red-200"
              : "bg-[#E8F0FE] text-[#041E49] border border-[#C2D7FA]"
          }`}
        >
          {msg.text}
        </div>
      )}

      {/* Main Inventory Table Card */}
      <div className="bg-white/95 backdrop-blur-xs rounded-3xl border border-[#DCE3EE] shadow-[0_4px_24px_rgba(15,23,42,0.04)] overflow-hidden">
        <div className="px-5 py-3 bg-[#F8FAFD] border-b border-[#EEF2F6] text-[11px] font-semibold tracking-wider text-[#5F6368] uppercase">
          {t(uiLang, "inventoryHeader")} ({filteredItems.length})
        </div>

        {/* Desktop Table */}
        <div className="hidden md:block overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#EEF2F6] text-[11px] font-semibold tracking-wider text-[#747775] uppercase bg-white">
                <th className="py-3 px-5">{t(uiLang, "colItemAliases")}</th>
                <th className="py-3 px-4 w-36">{t(uiLang, "colCategory")}</th>
                <th className="py-3 px-4 w-32">{t(uiLang, "colPrice")}</th>
                <th className="py-3 px-4 w-60">{t(uiLang, "colStock")}</th>
                <th className="py-3 px-5 w-24 text-right">{t(uiLang, "colActions")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F1F5F9]">
              {filteredItems.map((it) => (
                <tr key={it.id} className="hover:bg-[#F8FAFD]/80 transition align-top">
                  <td className="py-3.5 px-5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-bold text-[#1F2937]">{it.name}</span>
                      {it.pack_size && (
                        <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-[#E8F0FE] text-[#0B57D0] font-semibold">
                          {it.pack_size}
                        </span>
                      )}
                    </div>
                    {renderAliasesBlock(it)}
                  </td>
                  <td className="py-3.5 px-4 align-middle">{renderCategorySelect(it)}</td>
                  <td className="py-3.5 px-4 align-middle">{renderPriceCell(it)}</td>
                  <td className="py-3.5 px-4 align-middle">{renderStockSummary(it)}</td>
                  <td className="py-3.5 px-5 align-middle text-right">
                    <div className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        aria-label={`Edit ${it.name}`}
                        onClick={() => openEditModal(it)}
                        className="p-1.5 rounded-full text-[#5F6368] hover:text-[#0B57D0] hover:bg-[#E8F0FE] transition"
                      >
                        <Pencil className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${it.name}`}
                        onClick={async () => {
                          await api.deleteItem(it.id);
                          await load();
                        }}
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

        {/* Mobile Responsive Rows */}
        <div className="md:hidden divide-y divide-[#F1F5F9]">
          {filteredItems.map((it) => (
            <div key={it.id} className="p-4 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-sm font-bold text-[#1F2937]">{it.name}</span>
                    {it.pack_size && (
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-[#E8F0FE] text-[#0B57D0] font-semibold">
                        {it.pack_size}
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    aria-label={`Edit ${it.name}`}
                    onClick={() => openEditModal(it)}
                    className="p-1.5 rounded-full text-[#5F6368] hover:text-[#0B57D0] hover:bg-[#E8F0FE]"
                  >
                    <Pencil className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${it.name}`}
                    onClick={async () => {
                      await api.deleteItem(it.id);
                      await load();
                    }}
                    className="p-1.5 rounded-full text-[#5F6368] hover:text-red-600 hover:bg-red-50"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2">
                {renderCategorySelect(it)}
                {renderPriceCell(it)}
              </div>

              {renderStockSummary(it)}

              {renderAliasesBlock(it)}
            </div>
          ))}
        </div>

        {filteredItems.length === 0 && (
          <div className="py-10 px-4 text-center text-xs text-[#747775]">
            No items match your search/filter.
          </div>
        )}
      </div>

      {/* Collapsible Secondary Tool: CSV Import */}
      {user.role === "owner" && (
        <div className="space-y-2.5">
          <details className="bg-white/95 rounded-3xl border border-[#DCE3EE] p-4 shadow-2xs">
            <summary className="text-xs font-bold text-[#1F2937] flex items-center gap-2 cursor-pointer select-none">
              <Upload className="w-4 h-4 text-[#0B57D0]" />
              {t(uiLang, "importCsv")}
            </summary>
            <div className="mt-3 space-y-2.5">
              <p className="text-[11px] text-[#5F6368]">{t(uiLang, "csvHelp")}</p>
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) f.text().then(setCsvText);
                }}
                className="block text-xs text-[#5F6368]"
              />
              <textarea
                rows={3}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                placeholder={
                  "name,category,pack_size,unit,price,total_units,units_sold,available_units,aliases\nChana Dal,loose,,kg,100,25,0,25,chana daal;चना दाल"
                }
                className="w-full p-3 border border-[#DCE3EE] rounded-2xl text-xs font-mono outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <button
                type="button"
                onClick={handleImportCsv}
                className="px-5 py-2 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-xs font-semibold transition"
              >
                Upload CSV
              </button>
            </div>
          </details>
        </div>
      )}

      {/* Merge Duplicate Modal */}
      {showMergeModal && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4"
          onClick={() => setShowMergeModal(false)}
        >
          <form
            onSubmit={handleMerge}
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] p-5 space-y-4"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-full bg-[#E8F0FE] text-[#0B57D0] flex items-center justify-center">
                  <Merge className="w-4 h-4" />
                </div>
                <h3 className="text-base font-bold text-[#1F2937]">{t(uiLang, "mergeItems")}</h3>
              </div>
              <button
                type="button"
                onClick={() => setShowMergeModal(false)}
                className="p-1.5 rounded-full text-[#5F6368] hover:text-[#1F2937] hover:bg-[#F0F4F9]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-[#5F6368] mb-1">
                  Source (remove)
                </label>
                <GeminiSelect
                  ariaLabel="Source item"
                  value={mergeSrc === "" ? "" : String(mergeSrc)}
                  onChange={(val) => setMergeSrc(val ? Number(val) : "")}
                  placeholder="Select duplicate item to remove..."
                  options={allItems.map((it) => ({
                    value: String(it.id),
                    label: it.name,
                  }))}
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-[#5F6368] mb-1">
                  Target (keep)
                </label>
                <GeminiSelect
                  ariaLabel="Target item"
                  value={mergeTgt === "" ? "" : String(mergeTgt)}
                  onChange={(val) => setMergeTgt(val ? Number(val) : "")}
                  placeholder="Select item to keep..."
                  options={allItems.map((it) => ({
                    value: String(it.id),
                    label: it.name,
                  }))}
                />
              </div>
            </div>

            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setShowMergeModal(false)}
                className="flex-1 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-sm font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "cancel")}
              </button>
              <button
                type="submit"
                disabled={!mergeSrc || !mergeTgt || mergeSrc === mergeTgt}
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Merge
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Add Item Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4">
          <form
            onSubmit={handleAdd}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#1F2937]">{t(uiLang, "addItem")}</h3>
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
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Item Name (e.g. Chana Dal, Maggi 70g)"
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <GeminiSelect
                ariaLabel={t(uiLang, "colCategory")}
                value={category}
                placeholder={t(uiLang, "selectCategory")}
                onChange={(val) => {
                  const c = val as ItemCategory;
                  setCategory(c);
                  if (c === "loose" && !["kg", "g", "l", "ml"].includes(unit)) setUnit("kg");
                  if (c === "packaged" && !["pack", "bottle"].includes(unit)) setUnit("pack");
                  if (c === "counted" && !["pcs", "dozen", "bunch"].includes(unit)) setUnit("pcs");
                }}
                options={[
                  { value: "loose", label: `${t(uiLang, "catLoose")} (kg / g / L / ml)` },
                  { value: "packaged", label: `${t(uiLang, "catPackaged")} (pack / bottle)` },
                  { value: "counted", label: `${t(uiLang, "catCounted")} (pcs / dozen / bunch)` },
                ]}
              />

              {category === "packaged" && (
                <input
                  value={packSize}
                  onChange={(e) => setPackSize(e.target.value)}
                  placeholder={t(uiLang, "packSizePlaceholder")}
                  className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                />
              )}

              <div className="grid grid-cols-2 gap-2">
                <GeminiSelect
                  ariaLabel="Unit"
                  value={unit}
                  onChange={setUnit}
                  options={unitOptions}
                />
                <input
                  required
                  type="number"
                  step="0.5"
                  min="0"
                  value={price}
                  onChange={(e) => setPrice(e.target.value)}
                  placeholder="Price ₹"
                  className="px-3 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                />
              </div>

              <div className="bg-[#F8FAFD] border border-[#E2E8F0] rounded-2xl p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#3C4043]">
                    {t(uiLang, "stockManagement")}
                  </span>
                  <span className="text-[11px] text-[#747775]">
                    {formatStockUnit(unit)}
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[11px] text-[#5F6368] mb-1">
                      {t(uiLang, "totalUnitsOptional")}
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={totalUnits}
                      onChange={(e) => setTotalUnits(e.target.value)}
                      placeholder="—"
                      className="w-full px-3 py-2 bg-white border border-[#DCE3EE] rounded-xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-[#5F6368] mb-1">
                      {t(uiLang, "availableUnitsOptional")}
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={availableUnits}
                      onChange={(e) => setAvailableUnits(e.target.value)}
                      placeholder={totalUnits !== "" ? totalUnits : "—"}
                      className="w-full px-3 py-2 bg-white border border-[#DCE3EE] rounded-xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div className="flex gap-2.5 pt-2">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="flex-1 py-2.5 rounded-full border border-[#DCE3EE] text-[#3C4043] text-sm font-semibold hover:bg-[#F8FAFD] transition"
              >
                {t(uiLang, "cancel")}
              </button>
              <button
                type="submit"
                className="flex-1 py-2.5 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white text-sm font-semibold transition"
              >
                {t(uiLang, "addItem")}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Edit Item / Set Price Modal */}
      {editingItem && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-end sm:items-center justify-center p-0 sm:p-4">
          <form
            onSubmit={handleSaveEdit}
            className="w-full sm:max-w-md bg-white rounded-t-3xl sm:rounded-3xl shadow-[0_20px_50px_rgba(15,23,42,0.18)] border border-[#E2E8F0] p-5 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#1F2937]">{t(uiLang, "editItemTitle")}</h3>
              <button
                type="button"
                onClick={() => setEditingItem(null)}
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
                className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
              />
              <GeminiSelect
                ariaLabel={t(uiLang, "colCategory")}
                value={editCategory}
                onChange={(val) => setEditCategory(val as ItemCategory)}
                options={[
                  { value: "loose", label: t(uiLang, "catLoose") },
                  { value: "packaged", label: t(uiLang, "catPackaged") },
                  { value: "counted", label: t(uiLang, "catCounted") },
                ]}
              />

              {editCategory === "packaged" && (
                <input
                  value={editPackSize}
                  onChange={(e) => setEditPackSize(e.target.value)}
                  placeholder={t(uiLang, "packSizePlaceholder")}
                  className="w-full px-3.5 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                />
              )}

              <div className="grid grid-cols-2 gap-2">
                <GeminiSelect
                  ariaLabel="Unit"
                  value={editUnit}
                  onChange={setEditUnit}
                  options={unitOptions}
                />
                <input
                  required
                  type="number"
                  step="0.5"
                  min="0"
                  value={editPrice}
                  onChange={(e) => setEditPrice(e.target.value)}
                  placeholder="Price ₹"
                  className="px-3 py-2.5 border border-[#DCE3EE] rounded-2xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                />
              </div>

              <div className="bg-[#F8FAFD] border border-[#E2E8F0] rounded-2xl p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#3C4043]">
                    {t(uiLang, "stockManagement")}
                  </span>
                  <span className="text-[11px] text-[#747775]">
                    {formatStockUnit(editUnit)}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-[11px] text-[#5F6368] mb-1">
                      {t(uiLang, "totalUnits")}
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={editTotalUnits}
                      onChange={(e) => {
                        const val = e.target.value;
                        setEditTotalUnits(val);
                        if (!editAvailManual && val !== "") {
                          const soldN = Number(editUnitsSold || 0);
                          const availN = Math.max(0, Number(val) - soldN);
                          setEditAvailableUnits(String(parseFloat(availN.toFixed(4))));
                        }
                      }}
                      placeholder="—"
                      className="w-full px-2.5 py-2 bg-white border border-[#DCE3EE] rounded-xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-[#5F6368] mb-1">
                      {t(uiLang, "unitsSoldLabel")}
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={editUnitsSold}
                      onChange={(e) => {
                        const val = e.target.value;
                        setEditUnitsSold(val);
                        if (!editAvailManual && editTotalUnits !== "") {
                          const availN = Math.max(0, Number(editTotalUnits) - Number(val || 0));
                          setEditAvailableUnits(String(parseFloat(availN.toFixed(4))));
                        }
                      }}
                      placeholder="0"
                      className="w-full px-2.5 py-2 bg-white border border-[#DCE3EE] rounded-xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-[#5F6368] mb-1">
                      {t(uiLang, "availableUnits")}
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={editAvailableUnits}
                      onChange={(e) => {
                        setEditAvailManual(true);
                        setEditAvailableUnits(e.target.value);
                      }}
                      placeholder="—"
                      className="w-full px-2.5 py-2 bg-white border border-[#DCE3EE] rounded-xl text-sm outline-none focus:ring-2 focus:ring-[#1A73E8]"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div className="flex gap-2.5 pt-2">
              <button
                type="button"
                onClick={() => setEditingItem(null)}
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
    </div>
  );
};
