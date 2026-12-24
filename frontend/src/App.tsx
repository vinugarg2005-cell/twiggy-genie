import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowUp,
  ArrowRight,
  Plus,
  Minus,
  Trash2,
  Leaf,
  Sparkles,
  ShoppingBag,
  MessageCircle,
  Clock,
  MapPin,
  Settings,
  LogOut,
  Menu,
  X,
  Check,
  Utensils,
  Package,
  ChevronRight,
} from "lucide-react";
import {
  api,
  stream,
  setToken,
  money,
  label,
  type Profile,
  type Cart,
  type Conversation,
  type Approval,
  type Message,
  type Order,
  type Reply,
} from "./api";

const cities = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const diets = ["veg", "jain", "eggetarian", "nonveg"];
const allergens = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
];
const base = "/chat/conversations";
const uuid = () => crypto.randomUUID();
const errorText = (e: unknown) =>
  e instanceof Error ? e.message : "Something went wrong. Please refresh.";
function Brand() {
  return (
    <div className="brand">
      <span className="brand-icon">
        <Leaf size={24} />
      </span>
      <span>
        twiggy<span className="brand-light"> genie</span>
        <small>GOOD FOOD. YOUR WAY.</small>
      </span>
    </div>
  );
}

export default function App() {
  const [profile, setProfile] = useState<Profile | null>(null),
    [notice, setNotice] = useState(""),
    [signup, setSignup] = useState(false),
    [authBusy, setAuthBusy] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]),
    [active, setActive] = useState(""),
    [messages, setMessages] = useState<Message[]>([]),
    [pending, setPending] = useState<Approval | null>(null),
    [cart, setCart] = useState<Cart | null>(null),
    [orders, setOrders] = useState<Order[]>([]);
  const [tab, setTab] = useState<"chat" | "orders">("chat"),
    [mobile, setMobile] = useState<"menu" | "cart" | null>(null),
    [editProfile, setEditProfile] = useState(false),
    [text, setText] = useState(""),
    [busy, setBusy] = useState(false),
    [loading, setLoading] = useState(false),
    [traces, setTraces] = useState<string[]>([]),
    [cancel, setCancel] = useState<Order | null>(null);
  const controller = useRef<AbortController | null>(null),
    epoch = useRef(0),
    lock = useRef(false),
    bottom = useRef<HTMLDivElement>(null);
  function logout() {
    epoch.current++;
    controller.current?.abort();
    setToken("");
    setSignup(false);
    setTab("chat");
    setLoading(false);
    setTraces([]);
    setText("");
    setMobile(null);
    setProfile(null);
    setMessages([]);
    setCart(null);
    setOrders([]);
    setPending(null);
    setActive("");
    setConversations([]);
    setEditProfile(false);
    setCancel(null);
    setBusy(false);
    lock.current = false;
  }
  useEffect(() => {
    const expired = () => {
      logout();
      setNotice("Your session has expired. Please sign in again.");
    };
    window.addEventListener("session-expired", expired);
    return () => window.removeEventListener("session-expired", expired);
  }, []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending, busy]);
  async function refresh(cid = active) {
    const version = epoch.current;
    const [c, o, list] = await Promise.all([
      api<Cart>("/cart"),
      api<Order[]>("/orders?limit=100"),
      api<Conversation[]>(base + "?limit=100"),
    ]);
    if (version !== epoch.current) return;
    setCart(c);
    setOrders(o);
    setConversations(list);
    if (cid) {
      const detail = await api<Conversation>(base + "/" + cid);
      if (version === epoch.current) setPending(detail.pending_approval);
    }
  }
  async function authenticate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setAuthBusy(true);
    setNotice("");
    const f = new FormData(e.currentTarget);
    try {
      const body: any = { email: f.get("email"), password: f.get("password") };
      if (signup)
        Object.assign(body, { city: f.get("city"), diet: f.get("diet") });
      const result = await api<{ access_token: string }>(
        "/auth/" + (signup ? "signup" : "login"),
        "POST",
        body,
      );
      setToken(result.access_token);
      const p = await api<Profile>("/users/me");
      setProfile(p);
      await refresh("");
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setAuthBusy(false);
    }
  }
  async function selectConversation(cid: string) {
    if (lock.current) return;
    setLoading(true);
    setNotice("");
    setMobile(null);
    setTab("chat");
    setTraces([]);
    const version = ++epoch.current;
    try {
      let all: Message[] = [];
      for (let offset = 0; ; offset += 100) {
        const page = await api<Message[]>(
          base + "/" + cid + "/messages?limit=100&offset=" + offset,
        );
        all = all.concat(page);
        if (page.length < 100) break;
      }
      const detail = await api<Conversation>(base + "/" + cid);
      if (epoch.current !== version) return;
      setActive(cid);
      setMessages(all);
      setPending(detail.pending_approval);
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      if (version === epoch.current) setLoading(false);
    }
  }
  function newConversation() {
    if (busy) return;
    epoch.current++;
    setActive("");
    setMessages([]);
    setPending(null);
    setTraces([]);
    setTab("chat");
    setMobile(null);
    setNotice("");
    setLoading(false);
  }
  async function run(message?: string, decision?: "approve" | "reject") {
    if (lock.current || loading) return;
    lock.current = true;
    setBusy(true);
    setNotice("");
    setTraces([]);
    setTab("chat");
    const version = epoch.current;
    controller.current = new AbortController();
    try {
      let cid = active;
      if (!cid) {
        const c = await api<Conversation>(base, "POST");
        cid = c.conversation_id;
        setActive(cid);
      }
      const path = decision
        ? base + "/" + cid + "/approvals/" + pending?.approval_id + "/resume"
        : base + "/" + cid + "/messages";
      const body = decision
        ? { decision, client_request_id: uuid() }
        : { message, client_message_id: uuid() };
      if (message) {
        setMessages((m) => [
          ...m,
          { id: uuid(), role: "user", content: message, cards: [] },
        ]);
        setText("");
      }
      await stream(
        path,
        body,
        (event, data) => {
          if (version !== epoch.current) return;
          if (event === "tool.started")
            setTraces((t) => [...t, label(data.name)]);
          if (event === "cart.updated") setCart(data);
          if (event === "approval.required") setPending(data);
          if (event === "run.error")
            setNotice(
              label(data.code) +
                ". Review your current cart before continuing.",
            );
          if (event === "run.completed") {
            const reply = data as Reply;
            setMessages((m) => [...m, reply.assistant_message]);
            setPending(reply.pending_approval);
            if (reply.status === "UNCERTAIN")
              setNotice(
                "The result is uncertain. Check orders before making another purchase.",
              );
          }
        },
        controller.current.signal,
      );
      if (version === epoch.current) await refresh(cid);
    } catch (e) {
      if (version === epoch.current) {
        setNotice(errorText(e));
        await refresh().catch(() => {});
      }
    } finally {
      if (version === epoch.current) {
        setBusy(false);
        lock.current = false;
      }
    }
  }
  async function changeItem(id: string, quantity?: number) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setNotice("");
    try {
      await api(
        "/cart/items/" + id,
        quantity === undefined ? "DELETE" : "PATCH",
        quantity === undefined ? undefined : { quantity },
      );
      await refresh();
    } catch (e) {
      setNotice(
        errorText(e) +
          " You can ask Genie for a quantity change to review any required budget approval.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!profile) return;
    const id = setInterval(() => {
      const v = epoch.current;
      api<Order[]>("/orders?limit=100")
        .then((o) => {
          if (v === epoch.current) setOrders(o);
        })
        .catch(() => {});
    }, 10000);
    return () => clearInterval(id);
  }, [profile]);
  async function saveProfile(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setNotice("");
    const f = new FormData(e.currentTarget);
    try {
      const address = String(f.get("address") || "").trim(),
        lat = String(f.get("lat") || ""),
        lng = String(f.get("lng") || "");
      if (Boolean(lat) !== Boolean(lng))
        throw new Error("Provide both latitude and longitude.");
      const p = await api<Profile>("/users/me", "PATCH", {
        city: f.get("city"),
        diet: f.get("diet") || null,
        allergens: f.getAll("allergens"),
        default_budget: f.get("budget") || null,
        address: address
          ? {
              text: address,
              lat: lat ? Number(lat) : null,
              lng: lng ? Number(lng) : null,
            }
          : null,
      });
      setProfile(p);
      setEditProfile(false);
      await refresh();
    } catch (e) {
      setNotice(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function confirmCancel() {
    if (!cancel || busy) return;
    setBusy(true);
    try {
      await api("/orders/" + cancel.order_id + "/cancel", "POST");
      setCancel(null);
      await refresh();
    } catch (e) {
      setNotice(errorText(e));
      setCancel(null);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!editProfile && !cancel) return;
    const prior = document.activeElement as HTMLElement;
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]');
    const focusables = () =>
      Array.from(
        dialog?.querySelectorAll<HTMLElement>(
          "button:not(:disabled), input, select, textarea",
        ) || [],
      );
    focusables()[0]?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) {
        setEditProfile(false);
        setCancel(null);
      }
      if (e.key === "Tab") {
        const nodes = focusables(),
          first = nodes[0],
          last = nodes.at(-1);
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      prior?.focus();
    };
  }, [editProfile, cancel, busy]);
  const suggestions = [
    ["A little inspiration", "Recommend vegetarian food under 400"],
    ["Comfort, on a plate", "Find me a comforting dinner"],
    ["Something with a kick", "Find spicy food that arrives in 30 minutes"],
  ];
  function Cards({ items }: { items: Message["cards"] }) {
    return (
      <div className="cards">
        {items.map((d) =>
          "dish_id" in d ? (
            <article className="food-card" key={d.dish_id}>
              <div className="food-meta">
                <span className={"diet " + d.veg_type}>
                  <i />
                  {label(d.veg_type)}
                </span>
                <span>★ {d.rating}</span>
              </div>
              <h3>{d.name}</h3>
              <p>{d.restaurant_name}</p>
              <div className="food-facts">
                <span>
                  <Clock size={13} /> {d.eta_minutes} min
                </span>
                <span>Spice {d.spice_level}/5</span>
              </div>
              <small>
                {d.allergens.length
                  ? "Contains " + d.allergens.map(label).join(", ")
                  : "No listed allergens"}
              </small>
              <footer>
                <strong>{money(d.price)}</strong>
                <button
                  className="small-button"
                  disabled={busy || !d.is_orderable}
                  onClick={() =>
                    run(
                      "Add one " +
                        d.name +
                        " from " +
                        d.restaurant_name +
                        " to my cart",
                    )
                  }
                >
                  {d.is_orderable ? "Choose" : "Unavailable"} <Plus size={14} />
                </button>
              </footer>
            </article>
          ) : "order_id" in d ? (
            <article className="food-card" key={d.order_id}>
              <span className="eyebrow">SIMULATED ORDER</span>
              <h3>{label(d.status)}</h3>
              <p>{d.items.map((x) => x.name).join(", ")}</p>
              <strong>{money(d.total)}</strong>
              <button onClick={() => setTab("orders")} className="text-button">
                View order <ArrowRight size={14} />
              </button>
            </article>
          ) : (
            <article className="food-card" key={d.restaurant_id}>
              <div className="food-meta">
                <span>{d.cuisine}</span>
                <span>★ {d.rating}</span>
              </div>
              <h3>{d.name}</h3>
              <p>
                {d.city} · {d.is_open ? "Open" : "Closed"}
              </p>
              <div className="food-facts">
                From {money(d.min_price)} · {d.eta_minutes} min
              </div>
              <button
                disabled={busy}
                onClick={() => run("Recommend food from " + d.name)}
                className="text-button"
              >
                Explore menu <ArrowRight size={14} />
              </button>
            </article>
          ),
        )}
      </div>
    );
  }
  if (!profile)
    return (
      <main className="auth">
        <section className="auth-story">
          <Brand />
          <div>
            <span className="eyebrow">LESS SCROLLING. MORE SAVORING.</span>
            <h1>
              Your next
              <br />
              great bite,
              <br />
              <em>just ask.</em>
            </h1>
            <p>
              A thoughtful little food companion.
              <br />
              For your cravings, your preferences, your day.
            </p>
          </div>
          <span className="auth-foot">
            <Leaf size={17} /> Made for the way you eat.
          </span>
        </section>
        <section className="auth-form">
          <div className="form-wrap">
            <span className="eyebrow">A TABLE JUST FOR YOU</span>
            <h2>{signup ? "Meet your Genie." : "Welcome back."}</h2>
            <p>
              {signup
                ? "A few details. A world of good food."
                : "Good food starts with a little conversation."}
            </p>
            {notice && (
              <div role="alert" className="error">
                {notice}
              </div>
            )}
            <form onSubmit={authenticate}>
              <label>
                Email
                <input
                  required
                  type="email"
                  name="email"
                  autoComplete="email"
                />
              </label>
              <label>
                Password
                <input
                  required
                  minLength={8}
                  maxLength={256}
                  type="password"
                  name="password"
                  autoComplete={signup ? "new-password" : "current-password"}
                />
              </label>
              {signup && (
                <div className="form-grid">
                  <label>
                    City
                    <select name="city">
                      {cities.map((c) => (
                        <option key={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Diet
                    <select name="diet">
                      {diets.map((d) => (
                        <option key={d} value={d}>
                          {label(d)}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}
              <button className="primary wide" disabled={authBusy}>
                {authBusy
                  ? "One moment…"
                  : signup
                    ? "Create account"
                    : "Sign in"}{" "}
                <ArrowRight size={17} />
              </button>
            </form>
            <button
              className="text-button"
              onClick={() => {
                setSignup(!signup);
                setNotice("");
              }}
            >
              {signup
                ? "Already have an account? Sign in"
                : "New here? Create an account"}
            </button>
            <p className="fine">
              Your preferences stay yours. Orders are simulated.
            </p>
          </div>
        </section>
      </main>
    );
  return (
    <div className="app-shell">
      <aside className={"sidebar " + (mobile === "menu" ? "open" : "")}>
        <Brand />
        <button
          className="mobile-close icon-button"
          aria-label="Close menu"
          onClick={() => setMobile(null)}
        >
          <X />
        </button>
        <button disabled={busy} className="new-chat" onClick={newConversation}>
          <Plus size={18} /> New conversation
        </button>
        <div className="nav-label">YOUR SPACE</div>
        <button
          className={"nav-item " + (tab === "chat" ? "selected" : "")}
          onClick={() => {
            setTab("chat");
            setMobile(null);
          }}
        >
          <Sparkles size={18} /> Ask Genie
        </button>
        <button
          className={"nav-item " + (tab === "orders" ? "selected" : "")}
          onClick={() => {
            setTab("orders");
            setMobile(null);
          }}
        >
          <Package size={18} /> Your orders <ChevronRight size={15} />
        </button>
        <div className="nav-label history-title">RECENT CONVERSATIONS</div>
        <div className="conversation-list">
          {conversations.length ? (
            conversations.map((c, i) => (
              <button
                disabled={busy}
                className={
                  "conversation " +
                  (active === c.conversation_id ? "current" : "")
                }
                key={c.conversation_id}
                onClick={() => selectConversation(c.conversation_id)}
              >
                <MessageCircle size={15} />
                <span>
                  Conversation {conversations.length - i}
                  <small>
                    {new Date(c.created_at).toLocaleDateString("en-IN", {
                      month: "short",
                      day: "numeric",
                    })}
                  </small>
                </span>
              </button>
            ))
          ) : (
            <p className="muted">Your conversations will live here.</p>
          )}
        </div>
        <div className="sidebar-bottom">
          <span className="avatar">
            {profile.email?.[0]?.toUpperCase() || "G"}
          </span>
          <button
            className="account"
            disabled={busy}
            onClick={() => setEditProfile(true)}
          >
            <b>Your preferences</b>
            <small>{profile.city || "Set your city"}</small>
          </button>
          <button className="icon-button" onClick={logout} aria-label="Log out">
            <LogOut size={17} />
          </button>
        </div>
      </aside>
      <main className="workspace">
        <header className="topbar">
          <button
            className="mobile-only icon-button"
            aria-label="Open menu"
            onClick={() => setMobile("menu")}
          >
            <Menu />
          </button>
          <div>
            <span className="status-dot" /> Your personal food companion
          </div>
          <button
            className="location"
            disabled={busy}
            onClick={() => setEditProfile(true)}
          >
            <MapPin size={15} />
            {profile.city || "Set location"}
            <ChevronRight size={13} />
          </button>
          <button
            className="mobile-only icon-button"
            aria-label="Open cart"
            onClick={() => setMobile("cart")}
          >
            <ShoppingBag />
          </button>
        </header>
        {notice && (
          <div className="error global-error" role="alert">
            {notice}
            <button
              className="icon-button"
              aria-label="Dismiss notice"
              onClick={() => setNotice("")}
            >
              <X size={16} />
            </button>
          </div>
        )}
        {tab === "chat" ? (
          <>
            <div className="chat-scroll">
              {loading ? (
                <div className="empty">Loading your conversation…</div>
              ) : !messages.length ? (
                <section className="welcome">
                  <div className="genie-seal">
                    <Sparkles size={30} />
                  </div>
                  <span className="eyebrow">A GOOD MEAL STARTS HERE</span>
                  <h1>
                    What sounds
                    <br />
                    <em>good today?</em>
                  </h1>
                  <p>
                    Tell me what you're craving. I'll find something
                    <br className="desktop-break" /> that fits your taste, time,
                    and budget.
                  </p>
                  <div className="preferences">
                    <span>
                      <Leaf size={13} />
                      {profile.diet ? label(profile.diet) : "Any diet"}
                    </span>
                    {profile.default_budget && (
                      <span>Budget {money(profile.default_budget)}</span>
                    )}
                    <button
                      disabled={busy}
                      onClick={() => setEditProfile(true)}
                    >
                      <Settings size={13} /> Personalize
                    </button>
                  </div>
                  <div className="suggestions">
                    {suggestions.map(([title, prompt], i) => (
                      <button key={title} onClick={() => run(prompt)}>
                        <span className="suggestion-number">0{i + 1}</span>
                        <strong>{title}</strong>
                        <span>{prompt}</span>
                        <ArrowRight size={17} />
                      </button>
                    ))}
                  </div>
                </section>
              ) : (
                <div className="messages">
                  {messages.map((m) => (
                    <article className={"message " + m.role} key={m.id}>
                      {m.role === "assistant" && (
                        <div className="message-sign">
                          <Sparkles size={16} /> GENIE
                        </div>
                      )}
                      <div className="message-text">{m.content}</div>
                      {m.cards?.length > 0 && <Cards items={m.cards} />}
                    </article>
                  ))}
                  {pending && (
                    <section className="approval" aria-label="Pending approval">
                      <span className="eyebrow">YOUR CALL</span>
                      <h3>{label(pending.type)}</h3>
                      {pending.change && <p>{pending.change}</p>}
                      {pending.items.map((i, n) => (
                        <div className="approval-line" key={n}>
                          <span>
                            {i.quantity} × {i.name}
                          </span>
                          <span>{money(i.line_total)}</span>
                        </div>
                      ))}
                      <div className="approval-total">
                        <span>Amount to approve</span>
                        <strong>{money(pending.amount)}</strong>
                      </div>
                      {pending.delivery_address && (
                        <p>
                          {pending.delivery_address.text || "City center"} ·{" "}
                          {pending.delivery_address.city}
                        </p>
                      )}
                      <small>
                        Valid until{" "}
                        {new Date(pending.expires_at).toLocaleTimeString()} ·{" "}
                        {pending.eta_minutes
                          ? pending.eta_minutes + " min estimated delivery"
                          : "Review before proceeding"}
                      </small>
                      <div className="approval-buttons">
                        <button
                          className="primary"
                          disabled={
                            busy ||
                            new Date(pending.expires_at).getTime() <= Date.now()
                          }
                          onClick={() => run(undefined, "approve")}
                        >
                          <Check size={16} />
                          Approve {money(pending.amount)}
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => run(undefined, "reject")}
                        >
                          Reject
                        </button>
                      </div>
                    </section>
                  )}
                </div>
              )}
              {traces.length > 0 && (
                <details className="traces">
                  <summary>
                    {busy ? "Genie is working" : "Steps taken"} ·{" "}
                    {traces.length} tools
                  </summary>
                  {traces.map((t, i) => (
                    <div key={i}>
                      <Check size={12} />
                      {t}
                    </div>
                  ))}
                </details>
              )}
              {busy && (
                <div className="thinking" role="status">
                  <span /> Finding your next good bite…
                </div>
              )}
              <div ref={bottom} />
            </div>
            <div className="composer-wrap">
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (text.trim()) run(text.trim());
                }}
              >
                <textarea
                  aria-label="Message Genie"
                  maxLength={2000}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="A craving, a budget, a little inspiration…"
                  rows={1}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (text.trim() && !busy) run(text.trim());
                    }
                  }}
                />
                <button
                  aria-label="Send message"
                  className="send"
                  disabled={busy || loading || !text.trim()}
                >
                  <ArrowUp size={21} />
                </button>
              </form>
              <p>
                Made around your preferences. Every order needs your say-so.
              </p>
            </div>
          </>
        ) : (
          <section className="orders">
            <span className="eyebrow">FROM YOUR TABLE</span>
            <h1>Your orders.</h1>
            <p className="muted">
              Simulated deliveries · Status refreshes every 10 seconds
            </p>
            {!orders.length ? (
              <div className="empty">
                <Package />
                <h3>No orders just yet.</h3>
                <p>Your next good meal starts with a conversation.</p>
                <button className="primary" onClick={() => setTab("chat")}>
                  Ask Genie
                </button>
              </div>
            ) : (
              orders.map((o) => (
                <article className="order-card" key={o.order_id}>
                  <div className="order-heading">
                    <span className="badge">{label(o.status)}</span>
                    <strong>{money(o.total)}</strong>
                  </div>
                  <h3>
                    {o.items.map((i) => i.quantity + " × " + i.name).join(", ")}
                  </h3>
                  <small>
                    {new Date(o.created_at).toLocaleString()} · #
                    {o.order_id.slice(0, 8)}
                  </small>
                  {o.status !== "CANCELLED" && (
                    <div className="lifecycle">
                      {[
                        "PLACED",
                        "ACCEPTED",
                        "PREPARING",
                        "OUT_FOR_DELIVERY",
                        "DELIVERED",
                      ].map((s, i) => (
                        <span
                          key={s}
                          className={
                            i <=
                            [
                              "PLACED",
                              "ACCEPTED",
                              "PREPARING",
                              "OUT_FOR_DELIVERY",
                              "DELIVERED",
                            ].indexOf(o.status)
                              ? "reached"
                              : ""
                          }
                        >
                          <i />
                          {label(s)}
                        </span>
                      ))}
                    </div>
                  )}
                  <p>
                    {o.delivery_address.text || "City center"} ·{" "}
                    {o.delivery_address.city}
                  </p>
                  {o.can_cancel && (
                    <button
                      disabled={busy}
                      className="text-button danger"
                      onClick={() => setCancel(o)}
                    >
                      Cancel order
                    </button>
                  )}
                </article>
              ))
            )}
          </section>
        )}
      </main>
      <aside className={"cart-panel " + (mobile === "cart" ? "open" : "")}>
        <header>
          <h2>
            Your bag{" "}
            <span>{cart?.items.reduce((s, i) => s + i.quantity, 0) || 0}</span>
          </h2>
          <button
            className="mobile-close icon-button"
            aria-label="Close cart"
            onClick={() => setMobile(null)}
          >
            <X />
          </button>
          <ShoppingBag size={19} />
        </header>
        <p className="muted">A little something to look forward to.</p>
        <div className="cart-items">
          {cart?.items.length ? (
            cart.items.map((i) => (
              <article className="cart-item" key={i.dish_id}>
                <div className="dish-icon">
                  <Utensils size={18} />
                </div>
                <div>
                  <h3>{i.name}</h3>
                  <p>{money(i.unit_price)} each</p>
                  <div className="quantity">
                    <button
                      aria-label={"Decrease " + i.name}
                      disabled={busy || i.quantity <= 1}
                      onClick={() => changeItem(i.dish_id, i.quantity - 1)}
                    >
                      <Minus size={13} />
                    </button>
                    <span>{i.quantity}</span>
                    <button
                      aria-label={"Increase " + i.name}
                      disabled={busy || i.quantity >= 999}
                      onClick={() => changeItem(i.dish_id, i.quantity + 1)}
                    >
                      <Plus size={13} />
                    </button>
                    <button
                      className="remove"
                      aria-label={"Remove " + i.name}
                      disabled={busy}
                      onClick={() => changeItem(i.dish_id)}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
                <strong>{money(i.line_total)}</strong>
              </article>
            ))
          ) : (
            <div className="cart-empty">
              <div>
                <ShoppingBag size={30} />
              </div>
              <h3>Room for something good.</h3>
              <p>
                Find a dish with Genie.
                <br />
                We'll keep it right here.
              </p>
            </div>
          )}
        </div>
        {cart?.warnings.map((w) => (
          <p className="cart-warning" key={w}>
            {label(w)}
          </p>
        ))}
        <div className="cart-footer">
          <div className="total">
            <span>Total</span>
            <strong>{money(cart?.total || 0)}</strong>
          </div>
          {cart?.eta_minutes && (
            <p>
              <Clock size={13} /> Estimated {cart.eta_minutes} minutes
            </p>
          )}
          <button
            disabled={busy || !cart?.items.length}
            className="primary wide"
            onClick={() => {
              setMobile(null);
              run("Preview my order for checkout");
            }}
          >
            Review order <ArrowRight size={17} />
          </button>
          <small>Review first. Confirm when you're ready.</small>
        </div>
      </aside>
      {mobile && (
        <button
          className="scrim"
          aria-label="Close panel"
          onClick={() => setMobile(null)}
        />
      )}
      {(editProfile || cancel) && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-label={cancel ? "Cancel order" : "Your preferences"}
          >
            <button
              className="icon-button modal-close"
              aria-label="Close dialog"
              onClick={() => {
                setEditProfile(false);
                setCancel(null);
              }}
            >
              <X />
            </button>
            {cancel ? (
              <>
                <span className="eyebrow">PLEASE CONFIRM</span>
                <h2>Cancel this order?</h2>
                <p>{cancel.items.map((i) => i.name).join(", ")}</p>
                <strong>{money(cancel.total)}</strong>
                <p>
                  Cancellation is permanent and only available before
                  preparation begins.
                </p>
                <button
                  className="primary"
                  disabled={busy}
                  onClick={confirmCancel}
                >
                  Confirm cancellation
                </button>
                <button className="text-button" onClick={() => setCancel(null)}>
                  Keep order
                </button>
              </>
            ) : (
              <>
                <span className="eyebrow">MADE AROUND YOU</span>
                <h2>Your preferences.</h2>
                {notice && (
                  <div role="alert" className="error">
                    {notice}
                  </div>
                )}
                <form onSubmit={saveProfile}>
                  <div className="form-grid">
                    <label>
                      City
                      <select
                        name="city"
                        defaultValue={profile.city || "Bengaluru"}
                      >
                        {cities.map((c) => (
                          <option key={c}>{c}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Diet
                      <select name="diet" defaultValue={profile.diet || ""}>
                        <option value="">No preference</option>
                        {diets.map((d) => (
                          <option key={d} value={d}>
                            {label(d)}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <fieldset>
                    <legend>Allergens to avoid</legend>
                    <div className="allergens">
                      {allergens.map((a) => (
                        <label key={a}>
                          <input
                            type="checkbox"
                            name="allergens"
                            value={a}
                            defaultChecked={profile.allergens.includes(a)}
                          />
                          {label(a)}
                        </label>
                      ))}
                    </div>
                  </fieldset>
                  <label>
                    Default budget (₹)
                    <input
                      name="budget"
                      type="number"
                      step=".01"
                      min=".01"
                      defaultValue={profile.default_budget || ""}
                      placeholder="Optional"
                    />
                  </label>
                  <label>
                    Delivery address
                    <textarea
                      name="address"
                      maxLength={500}
                      defaultValue={profile.address?.text || ""}
                      placeholder="Your address"
                    />
                  </label>
                  <div className="form-grid">
                    <label>
                      Latitude
                      <input
                        name="lat"
                        type="number"
                        min="-90"
                        max="90"
                        step="any"
                        defaultValue={profile.address?.lat ?? ""}
                      />
                    </label>
                    <label>
                      Longitude
                      <input
                        name="lng"
                        type="number"
                        min="-180"
                        max="180"
                        step="any"
                        defaultValue={profile.address?.lng ?? ""}
                      />
                    </label>
                  </div>
                  <small>
                    Without coordinates, delivery estimates use your city
                    center.
                  </small>
                  <button className="primary wide" disabled={busy}>
                    Save preferences <Check size={16} />
                  </button>
                </form>
              </>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
