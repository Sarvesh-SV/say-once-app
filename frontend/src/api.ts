import type {
  AgentMode,
  CommittedTransaction,
  CustomerLedgerEntry,
  CustomerRecord,
  CustomerSummary,
  InventoryItem,
  SalesSummary,
  SessionUser,
  Shop,
  TurnResponse,
} from "./types";

const TOKEN_KEY = "kiranavoice_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (err?.detail) msg = String(err.detail);
    } catch {
      // ignore non-json error
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export interface AuthPayload {
  token: string;
  shop: Shop;
  user: SessionUser;
}

export const api = {
  createShop: (data: {
    shop_name: string;
    city: string;
    language: string;
    upi_id: string;
    username: string;
    password: string;
  }) =>
    apiFetch<AuthPayload>("/api/auth/create-shop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  joinShop: (data: { shop_code: string; username: string; password: string }) =>
    apiFetch<AuthPayload>("/api/auth/join", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  login: (data: { shop_code: string; username: string; password: string }) =>
    apiFetch<AuthPayload>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  getMe: () => apiFetch<{ shop: Shop; user: SessionUser }>("/api/auth/me"),

  getSession: (mode: AgentMode, sessionId: string) =>
    apiFetch<{
      phase: string;
      language: string;
      draft_lines: TurnResponse["draft_lines"];
      open_questions: TurnResponse["open_questions"];
      total_amount: number;
    }>(`/api/session/${mode}/${encodeURIComponent(sessionId)}`),

  sendTurnJson: (data: {
    session_id: string;
    mode: AgentMode;
    text?: string;
    ui_action?: "confirm" | "cancel" | "bill_pay";
    ui_choices?: Array<{ line_id: string; item_id: number | null }>;
    ui_credit?: { customer_id?: number | null; customer_name?: string | null };
  }) =>
    apiFetch<TurnResponse>("/api/turn/json", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  sendAudioTurn: (data: {
    session_id: string;
    mode: AgentMode;
    audioBlob: Blob;
  }) => {
    const form = new FormData();
    form.append("session_id", data.session_id);
    form.append("mode", data.mode);
    form.append("audio_format", "wav");
    form.append("audio", data.audioBlob, "recording.wav");
    return apiFetch<TurnResponse>("/api/turn", {
      method: "POST",
      body: form,
    });
  },

  confirmManageAction: (actionId: string) =>
    apiFetch<{ status: string }>(`/api/manage/confirm/${encodeURIComponent(actionId)}`, {
      method: "POST",
    }),

  cancelManageAction: (actionId: string) =>
    apiFetch<{ status: string }>(`/api/manage/cancel/${encodeURIComponent(actionId)}`, {
      method: "POST",
    }),

  removeAlias: (aliasId: number) =>
    apiFetch<{ removed_alias_id: number }>(`/api/aliases/${aliasId}`, {
      method: "DELETE",
    }),

  addAlias: (itemId: number, spoken: string, lang = "hi") =>
    apiFetch<{ alias: { id: number } | null; created: boolean }>(
      `/api/inventory/${itemId}/aliases`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ spoken, lang }),
      }
    ),

  listInventory: (search?: string) => {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return apiFetch<{ items: InventoryItem[] }>(`/api/inventory${q}`);
  },

  createItem: (data: {
    name: string;
    category: "loose" | "packaged" | "counted";
    pack_size: string;
    unit: string;
    price: number;
    stock: number | null;
    total_units?: number | null;
    units_sold?: number;
    available_units?: number | null;
    aliases: string[];
  }) =>
    apiFetch<InventoryItem>("/api/inventory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  updateItem: (
    itemId: number,
    data: {
      name?: string;
      category?: "loose" | "packaged" | "counted";
      pack_size?: string;
      unit?: string;
      price?: number;
      stock?: number | null;
      clear_stock?: boolean;
      total_units?: number | null;
      clear_total_units?: boolean;
      units_sold?: number;
      available_units?: number | null;
      clear_available_units?: boolean;
    }
  ) =>
    apiFetch<InventoryItem>(`/api/inventory/${itemId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  deleteItem: (itemId: number) =>
    apiFetch<{ deleted_item_id: number }>(`/api/inventory/${itemId}`, {
      method: "DELETE",
    }),

  mergeItems: (source_item_id: number, target_item_id: number) =>
    apiFetch<InventoryItem>("/api/inventory/merge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_item_id, target_item_id }),
    }),

  importCsv: (csv_text: string) => {
    const form = new FormData();
    form.append("csv_text", csv_text);
    return apiFetch<{ created: number; updated: number; aliases_added: number; errors: string[] }>(
      "/api/inventory/import",
      { method: "POST", body: form }
    );
  },

  getSalesSummary: (days: number) =>
    apiFetch<SalesSummary>(`/api/sales/summary?days=${days}`),

  getTransactions: () =>
    apiFetch<{ transactions: CommittedTransaction[] }>("/api/sales/transactions?limit=50"),

  updateSettings: (data: {
    name?: string;
    city?: string;
    language?: string;
    upi_id?: string;
  }) =>
    apiFetch<Shop>("/api/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  listCustomers: (search?: string) => {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return apiFetch<{ customers: CustomerRecord[]; summary: CustomerSummary }>(
      `/api/customers${q}`
    );
  },

  createCustomer: (data: {
    name: string;
    phone?: string;
    outstanding_amount?: number;
  }) =>
    apiFetch<CustomerRecord>("/api/customers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  getCustomerDetail: (customerId: number) =>
    apiFetch<{
      customer: CustomerRecord;
      ledger: CustomerLedgerEntry[];
      transactions: CommittedTransaction[];
    }>(`/api/customers/${customerId}`),

  updateCustomer: (
    customerId: number,
    data: { name?: string; phone?: string }
  ) =>
    apiFetch<CustomerRecord>(`/api/customers/${customerId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),

  deleteCustomer: (customerId: number) =>
    apiFetch<{ deleted_customer_id: number }>(`/api/customers/${customerId}`, {
      method: "DELETE",
    }),

  payCustomerCredit: (
    customerId: number,
    data: { amount: number; note?: string }
  ) =>
    apiFetch<{ customer: CustomerRecord; entry: CustomerLedgerEntry }>(
      `/api/customers/${customerId}/pay`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      }
    ),

  markTransactionPaid: (transactionId: number) =>
    apiFetch<{ transaction: CommittedTransaction }>(
      `/api/transactions/${transactionId}/pay`,
      { method: "POST" }
    ),

  assignTransactionCredit: (
    transactionId: number,
    data: { customer_id?: number | null; customer_name?: string | null; phone?: string }
  ) =>
    apiFetch<{ transaction: CommittedTransaction; customer: CustomerRecord }>(
      `/api/transactions/${transactionId}/credit`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      }
    ),
};
