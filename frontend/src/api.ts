export type Profile = {
  email: string;
  diet: string | null;
  city: string | null;
  allergens: string[];
  default_budget: string | null;
  address: { text: string; lat: number | null; lng: number | null } | null;
};
export type Line = {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: string;
  line_total: string;
};
export type Cart = {
  items: Line[];
  total: string;
  revision: number;
  eta_minutes: number | null;
  warnings: string[];
  checkout_allowed: boolean;
};
export type Order = {
  order_id: string;
  status: string;
  total: string;
  items: Line[];
  can_cancel: boolean;
  created_at: string;
  eta_minutes: number;
  delivery_address: { text: string | null; city: string; source: string };
};
export type Dish = {
  dish_id: string;
  name: string;
  restaurant_name: string;
  price: string;
  rating: string;
  veg_type: string;
  spice_level: number;
  eta_minutes: number;
  allergens: string[];
  is_orderable: boolean;
};
export type Restaurant = {
  restaurant_id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: string;
  min_price: string;
  eta_minutes: number;
  is_open: boolean;
  matching_dishes: number;
};
export type Approval = {
  approval_id: string;
  type: string;
  amount: string;
  expires_at: string;
  items: Line[];
  change: string | null;
  order_id: string | null;
  cart_revision: number | null;
  delivery_address?: { text: string; city: string; source: string };
  eta_minutes: number | null;
};
export type Conversation = {
  conversation_id: string;
  created_at: string;
  pending_approval: Approval | null;
};
export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  cards: (Dish | Restaurant | Order)[];
};
export type Reply = {
  assistant_message: Message;
  pending_approval: Approval | null;
  error: string | null;
  status: string;
};
export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
  }
}
let token = "";
export function setToken(value: string) {
  token = value;
}
export async function request(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
) {
  const r = await fetch("/api" + path, {
    method,
    signal,
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401 && token) {
    token = "";
    window.dispatchEvent(new Event("session-expired"));
  }
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw new ApiError(
      d.error?.code || String(r.status),
      d.error?.message ||
        (typeof d.detail === "string"
          ? d.detail
          : "Please check the entered information."),
    );
  }
  return r;
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  return (await request(path, method, body)).json();
}
export async function stream(
  path: string,
  body: unknown,
  onEvent: (event: string, data: any) => void,
  signal: AbortSignal,
) {
  const r = await fetch("/api" + path, {
    method: "POST",
    signal,
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
  });
  if (r.status === 401) {
    setToken("");
    window.dispatchEvent(new Event("session-expired"));
  }
  if (!r.ok || !r.body)
    throw new Error(
      "Unable to start this request. Refresh before trying again.",
    );
  const reader = r.body.getReader(),
    decoder = new TextDecoder();
  let buffer = "",
    done = false;
  try {
    while (true) {
      const next = await reader.read();
      buffer += decoder
        .decode(next.value, { stream: !next.done })
        .replace(/\r\n/g, "\n");
      let boundary: number;
      while ((boundary = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const event = frame
          .split("\n")
          .find((l) => l.startsWith("event:"))
          ?.slice(6)
          .trim();
        const data = frame
          .split("\n")
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).trim())
          .join("\n");
        if (event && data) {
          onEvent(event, JSON.parse(data));
          if (event === "run.completed") done = true;
        }
      }
      if (next.done) break;
    }
    if (!done)
      throw new Error(
        "Connection ended before the outcome was verified. Refresh your cart and orders. Do not repeat a purchase automatically.",
      );
  } finally {
    reader.releaseLock();
  }
}
export const money = (v: string | number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(Number(v));
export const label = (v: string) => v.replaceAll("_", " ").toLowerCase();
