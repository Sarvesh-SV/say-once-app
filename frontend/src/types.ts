export type UiLang = "en" | "hi";
export type AppTab = "chat" | "customers" | "inventory" | "sales" | "settings";
export type AgentMode = "new_bill" | "manage";
export type ItemCategory = "loose" | "packaged" | "counted";

export interface Shop {
  id: number;
  name: string;
  city: string;
  language: string;
  upi_id: string;
  shop_code: string;
  created_at: string;
}

export interface SessionUser {
  user_id: number;
  shop_id: number;
  shop_code: string;
  username: string;
  role: "owner" | "staff";
}

export interface CandidateOption {
  id: number;
  name: string;
  pack_size?: string;
  unit: string;
  price: number;
  score: number;
}

export interface DraftLine {
  line_id: string;
  spoken: string;
  transliterated: string;
  category: ItemCategory;
  pack_size?: string;
  qty: number;
  unit: string;
  item_id: number | null;
  item_name: string | null;
  item_unit: string | null;
  unit_price: number | null;
  line_total: number | null;
  status:
    | "resolved"
    | "needs_choice"
    | "needs_price"
    | "needs_basis"
    | "needs_qty"
    | "needs_inventory_confirm"
    | "unresolved";
  candidates: CandidateOption[];
  is_one_off: boolean;
}

export interface OpenQuestion {
  line_id: string;
  kind:
    | "choice"
    | "price"
    | "basis"
    | "whole_qty"
    | "inventory_price_sync"
    | "confirm_fallback"
    | "credit_customer";
  spoken: string;
  qty: number;
  unit: string;
  candidates: Array<CandidateOption & { customer_code?: string; phone?: string; outstanding_amount?: number; purchase_count?: number }>;
  inline_price?: number | null;
  prompt: string;
}

export interface LearnedAlias {
  id: number;
  item_id: number;
  spoken: string;
  transliterated: string;
  folded: string;
}

export interface CommittedTransaction {
  id: number;
  total_amount: number;
  payment_status?: string;
  customer_id?: number | null;
  customer_name?: string;
  created_at: string;
  lines: Array<{
    id: number;
    item_name: string;
    spoken: string;
    qty: number;
    unit: string;
    unit_price: number;
    line_total: number;
  }>;
}

export interface CustomerRecord {
  id: number;
  shop_id: number;
  customer_code: string;
  name: string;
  phone: string;
  purchase_count: number;
  outstanding_amount: number;
  total_purchased: number;
  created_at: string;
  updated_at: string;
}

export interface CustomerSummary {
  total_customers: number;
  total_outstanding: number;
  total_credit_sales: number;
  due_customers: number;
}

export interface CustomerLedgerEntry {
  id: number;
  shop_id: number;
  customer_id: number;
  transaction_id: number | null;
  entry_type: "credit_added" | "payment_received";
  amount: number;
  note: string;
  created_at: string;
}

export interface PendingManageConfirmation {
  action_id: string;
  action_type: "update_item" | "delete_item";
  item_id: number;
  item_name: string;
  summary: string;
}

export interface TurnResponse {
  thread_id: string;
  phase: string;
  language: string;
  transcript: string;
  reply: string;
  draft_lines: DraftLine[];
  open_questions: OpenQuestion[];
  total_amount: number;
  committed_transaction: CommittedTransaction | null;
  credit_customer?: CustomerRecord | null;
  learned_aliases: LearnedAlias[];
  manage_response: {
    reply: string;
    pending_confirmation?: PendingManageConfirmation | null;
  } | null;
}

export interface AliasItem {
  id: number;
  spoken: string;
  transliterated: string;
  lang: string;
  source: string;
}

export interface InventoryItem {
  id: number;
  name: string;
  category: ItemCategory;
  pack_size: string;
  unit: string;
  price: number;
  stock: number | null;
  total_units: number | null;
  units_sold: number;
  available_units: number | null;
  aliases: AliasItem[];
}

export interface SalesSummary {
  days: number;
  bill_count: number;
  total_revenue: number;
  top_items: Array<{
    item_name: string;
    unit: string;
    total_qty: number;
    total_sales: number;
  }>;
}
