import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Activity, ArrowDownToLine, ArrowRight, Bot, Check, ChevronDown,
  ChevronLeft, ChevronRight, CircleHelp, ClipboardCheck, Code2, Cpu,
  Database, Eye, FileImage, FileText, HardDrive, KeyRound, LayoutDashboard,
  LockKeyhole, LogOut, Menu, MessageSquare, Network, Plus, Radar,
  Search, Send, Settings2, Shield, ShieldAlert, ShieldCheck, Sparkles, Terminal, Copy,
  Trash2, Upload, Users, Workflow, X, Zap,
} from "lucide-react";
import { PrismLight as SyntaxHighlighter } from "react-syntax-highlighter";
import { oneDark } from "react-syntax-highlighter/dist/esm/styles/prism";
import python from "react-syntax-highlighter/dist/esm/languages/prism/python";
import javascript from "react-syntax-highlighter/dist/esm/languages/prism/javascript";
import typescript from "react-syntax-highlighter/dist/esm/languages/prism/typescript";
import json from "react-syntax-highlighter/dist/esm/languages/prism/json";
import sql from "react-syntax-highlighter/dist/esm/languages/prism/sql";
import bash from "react-syntax-highlighter/dist/esm/languages/prism/bash";
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

type User = { id: number; email: string; full_name: string; role: string };
type Status = {
  deployment_mode: string; ollama_online: boolean; cloud_api_configured: boolean;
  simulation_mode: boolean; models: string[]; model?: string; hardware: {
    cpu_percent: number; ram_used_gb: number; ram_total_gb: number; ram_percent: number;
  }; zero_egress: boolean; security_score: number;
};
type Conversation = { id: string; title: string; messages: Message[]; updated_at: string };
type Message = {
  id?: number; role: "user" | "assistant"; content: string; security?: { risk: string; score: number };
  pii_redactions?: Record<string, number>; exif_stripped?: boolean; streaming?: boolean;
};
type DocumentItem = { id: string; filename: string; uploaded_at: string; size_bytes: number; chunk_count: number; owner_name?: string };
type AuditEvent = { id: number; username: string; action: string; role: string; details_json: string; created_at: string };
type Stage = { name: string; latency_ms: number; output: string };

SyntaxHighlighter.registerLanguage("python", python);
SyntaxHighlighter.registerLanguage("javascript", javascript);
SyntaxHighlighter.registerLanguage("typescript", typescript);
SyntaxHighlighter.registerLanguage("json", json);
SyntaxHighlighter.registerLanguage("sql", sql);
SyntaxHighlighter.registerLanguage("bash", bash);

const WORKSPACES = [
  { id: "dashboard", label: "Command Dashboard", icon: LayoutDashboard },
  { id: "chat", label: "Sovereign Chat", icon: MessageSquare },
  { id: "agents", label: "Agent Orchestration", icon: Workflow },
  { id: "vision", label: "Vision Studio", icon: Eye },
  { id: "vault", label: "Knowledge Vault", icon: Database },
  { id: "security", label: "Security & Audit", icon: ShieldCheck },
];
const EMPTY_STATUS: Status = {
  deployment_mode: "on_premise", ollama_online: false, cloud_api_configured: false,
  simulation_mode: true, models: [], hardware: { cpu_percent: 0, ram_used_gb: 0, ram_total_gb: 0, ram_percent: 0 },
  zero_egress: true, security_score: 100,
};

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers, credentials: "include" });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    const detail = payload?.detail;
    throw new Error(typeof detail === "string" ? detail : detail?.message || `Request failed (${response.status})`);
  }
  return payload as T;
}

function downloadFile(filename: string, content: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>(EMPTY_STATUS);
  const [workspace, setWorkspace] = useState("dashboard");
  const [collapsed, setCollapsed] = useState(false);
  const [model, setModel] = useState("");
  const [simulation, setSimulation] = useState(true);
  const [notice, setNotice] = useState("");

  const refreshStatus = useCallback(async () => {
    try {
      const next = await api<Status>("/api/v1/system/status");
      setStatus(next);
      setSimulation(next.simulation_mode);
      setModel((previous) => previous || next.model || next.models[0] || "qwen2.5-coder:7b");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "System status unavailable.");
    }
  }, []);

  useEffect(() => {
    void refreshStatus();
    const timer = window.setInterval(() => void refreshStatus(), 15000);
    api<{ user: User }>("/api/v1/auth/me").then((result) => setUser(result.user)).catch(() => undefined);
    return () => window.clearInterval(timer);
  }, [refreshStatus]);

  const notify = useCallback((message: string) => {
    setNotice(message);
    window.setTimeout(() => setNotice(""), 3800);
  }, []);

  const signOut = async () => {
    try { await api("/api/v1/auth/logout", { method: "POST" }); } finally { setUser(null); }
  };

  if (!user) {
    return <AuthScreen onSignedIn={setUser} />;
  }

  const firstName = user.full_name?.trim().split(/\s+/)[0] || user.email.split("@")[0];
  const liveAvailable = status.ollama_online || status.cloud_api_configured;
  const visibleWorkspaces = WORKSPACES.filter((item) =>
    item.id !== "security" || user.role === "Admin" || user.role === "Auditor",
  );
  const active = WORKSPACES.find((item) => item.id === workspace) || WORKSPACES[0];
  const ActiveIcon = active.icon;

  return (
    <div className="min-h-screen bg-[#07090D] text-[#E8EDF2]">
      <aside className={`fixed inset-y-0 left-0 z-30 flex flex-col border-r border-white/[.07] bg-[#090C10] transition-all duration-200 ${collapsed ? "w-[76px]" : "w-[240px]"}`}>
        <div className="flex h-[60px] items-center gap-3 border-b border-white/[.07] px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#76B900]/30 bg-[#76B900]/10 text-sm font-bold text-[#76B900]">S/</div>
          {!collapsed && <div><div className="text-[13px] font-semibold tracking-tight">Sovereign Workbench</div><div className="mono text-[9px] tracking-[.18em] text-slate-500">PRIVATE BY DESIGN</div></div>}
        </div>
        <div className="px-3 pt-5 pb-2">
          {!collapsed && <div className="mono mb-2 px-2 text-[9px] uppercase tracking-[.17em] text-slate-600">Workspaces</div>}
          <nav className="space-y-1">
            {visibleWorkspaces.map((item) => {
              const Icon = item.icon;
              const selected = workspace === item.id;
              return (
                <button key={item.id} onClick={() => setWorkspace(item.id)} title={collapsed ? item.label : undefined}
                  className={`group flex w-full items-center gap-3 rounded-lg px-2.5 py-2.5 text-left text-[12px] transition ${selected ? "bg-[#76B900]/10 text-[#A6E347]" : "text-slate-400 hover:bg-white/[.045] hover:text-slate-100"}`}>
                  <Icon size={16} strokeWidth={selected ? 2.2 : 1.8} />
                  {!collapsed && <span className="flex-1">{item.label}</span>}
                  {!collapsed && selected && <span className="h-1 w-1 rounded-full bg-[#76B900]" />}
                </button>
              );
            })}
          </nav>
        </div>
        <div className="mt-auto border-t border-white/[.07] p-3">
          <button onClick={() => setCollapsed(!collapsed)} className="mb-3 flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-slate-500 hover:bg-white/[.04] hover:text-slate-200" title="Collapse navigation">
            {collapsed ? <ChevronRight size={16} /> : <><ChevronLeft size={16} /><span className="text-[11px]">Collapse menu</span></>}
          </button>
          <div className={`flex items-center gap-2.5 rounded-xl border border-white/[.06] bg-white/[.025] p-2.5 ${collapsed ? "justify-center" : ""}`}>
            <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#17201A] text-[11px] font-semibold text-[#9ED83A]">{firstName.slice(0, 1).toUpperCase()}</div>
            {!collapsed && <div className="min-w-0 flex-1"><div className="truncate text-[11px] font-medium">{user.full_name || user.email}</div><div className="text-[10px] text-slate-500">{user.role}</div></div>}
          </div>
          <button onClick={signOut} title={collapsed ? "Sign out" : undefined} className="mt-2 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[11px] text-slate-500 hover:bg-white/[.04] hover:text-slate-200">
            <LogOut size={15} /> {!collapsed && "Sign out"}
          </button>
        </div>
      </aside>

      <div className={`min-h-screen transition-[margin] duration-200 ${collapsed ? "ml-[76px]" : "ml-[240px]"}`}>
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-white/[.07] bg-[#090C10]/90 px-7 backdrop-blur-xl">
          <div className="flex items-center gap-3">
            <div className="grid h-7 w-7 place-items-center rounded-md bg-white/[.04] text-slate-400"><ActiveIcon size={15} /></div>
            <div className="text-[12px] font-medium text-slate-200">{active.label}</div>
            <div className="mx-1 h-4 w-px bg-white/[.09]" />
            <span className="flex items-center gap-2 rounded-full border border-white/[.08] bg-white/[.025] px-2.5 py-1 text-[10px] text-slate-400">
              <span className={`live-dot h-1.5 w-1.5 rounded-full ${status.deployment_mode === "cloud_showcase" ? "bg-sky-400" : "bg-[#76B900]"}`} />
              {status.deployment_mode === "cloud_showcase" ? "Cloud Showcase" : "On-Premise"}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <label className="hidden items-center gap-2 rounded-lg border border-white/[.07] bg-white/[.025] px-2.5 py-1.5 sm:flex">
              <Bot size={13} className="text-slate-500" />
              <select aria-label="Model" value={model} onChange={(event) => setModel(event.target.value)} className="max-w-[175px] bg-transparent text-[10px] text-slate-300 outline-none">
                {[...new Set([...(status.models || []), ...(status.model ? [status.model] : []), model].filter(Boolean))].map((option) => <option key={option} value={option} className="bg-[#11161C]">{option}</option>)}
              </select>
              <ChevronDown size={12} className="text-slate-600" />
            </label>
            <button disabled={!liveAvailable} onClick={() => setSimulation(!simulation)} title={!liveAvailable ? "Simulation mode is the only available runtime." : undefined} className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-[10px] disabled:cursor-not-allowed ${simulation ? "border-white/[.09] bg-white/[.025] text-slate-400" : "border-[#76B900]/25 bg-[#76B900]/[.07] text-[#9ED83A]"}`}>
              <span className={`h-1.5 w-1.5 rounded-full ${simulation ? "bg-amber-400" : "bg-[#76B900]"}`} />{simulation ? "Simulation" : "Live"}
            </button>
            <div className="ml-1 grid h-7 w-7 place-items-center rounded-full border border-white/[.08] bg-white/[.04] text-[10px] text-slate-300">{firstName.slice(0, 1).toUpperCase()}</div>
          </div>
        </header>

        <main className="mx-auto max-w-[1500px] px-7 py-7">
          {notice && <div className="fixed right-6 top-[72px] z-50 flex max-w-md items-center gap-2 rounded-xl border border-white/10 bg-[#151B22] px-4 py-3 text-xs shadow-xl"><CircleHelp size={15} className="text-[#A6E347]" />{notice}<button onClick={() => setNotice("")} className="ml-2 text-slate-500"><X size={14} /></button></div>}
          {workspace === "dashboard" && <Dashboard user={user} firstName={firstName} status={status} setWorkspace={setWorkspace} />}
          {workspace === "chat" && <ChatWorkspace model={model} simulation={simulation} notify={notify} />}
          {workspace === "agents" && <AgentsWorkspace model={model} simulation={simulation} notify={notify} />}
          {workspace === "vision" && <VisionWorkspace model={model} simulation={simulation} notify={notify} />}
          {workspace === "vault" && <VaultWorkspace model={model} simulation={simulation} notify={notify} />}
          {workspace === "security" && <SecurityWorkspace user={user} notify={notify} />}
        </main>
      </div>
    </div>
  );
}

function AuthScreen({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const checks = [
    ["10+ characters", password.length >= 10],
    ["Uppercase", /[A-Z]/.test(password)],
    ["Lowercase", /[a-z]/.test(password)],
    ["Number", /\d/.test(password)],
    ["Symbol", /[^A-Za-z0-9]/.test(password)],
  ] as const;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const result = await api<{ user: User }>(`/api/v1/auth/${mode === "login" ? "login" : "register"}`, {
        method: "POST",
        body: JSON.stringify(mode === "login" ? { email, password } : { email, full_name: fullName, password }),
      });
      onSignedIn(result.user);
    } catch (issue) {
      setError(issue instanceof Error ? issue.message : "Authentication failed.");
    } finally { setLoading(false); }
  };
  return (
    <div className="grid min-h-screen bg-[#07090D] lg:grid-cols-[1.05fr_.95fr]">
      <section className="grid-dots relative hidden flex-col justify-between overflow-hidden border-r border-white/[.07] p-12 lg:flex">
        <div className="absolute inset-0 bg-gradient-to-br from-[#76B900]/[.07] via-transparent to-transparent" />
        <div className="relative flex items-center gap-3"><div className="grid h-10 w-10 place-items-center rounded-xl border border-[#76B900]/30 bg-[#76B900]/10 font-bold text-[#76B900]">S/</div><div><div className="font-semibold">Sovereign AI Workbench</div><div className="mono mt-1 text-[9px] tracking-[.2em] text-slate-500">SIH26117 · PRIVATE BY DESIGN</div></div></div>
        <div className="relative max-w-[610px] pb-10">
          <div className="mb-5 flex items-center gap-2 text-[10px] uppercase tracking-[.2em] text-[#A6E347]"><span className="h-px w-8 bg-[#76B900]" /> Sovereign Intelligence Platform</div>
          <h1 className="max-w-xl text-5xl font-semibold leading-[1.08] tracking-[-.05em] text-slate-50 xl:text-6xl">Private intelligence.<br /><span className="text-slate-500">Enterprise control.</span></h1>
          <p className="mt-5 max-w-lg text-sm leading-7 text-slate-400">Run local open-weight models, coordinate governed workflows, and keep every decision inside your enclave.</p>
          <div className="mt-10 grid gap-3 sm:grid-cols-3">
            <ValueCard icon={<Network size={16} />} title="Air-gapped inference" detail="Local-first model routing" />
            <ValueCard icon={<ShieldCheck size={16} />} title="Verifiable audit" detail="Hash-chained event ledger" />
            <ValueCard icon={<ShieldAlert size={16} />} title="Prompt firewall" detail="Deterministic risk controls" />
          </div>
        </div>
        <div className="relative flex items-center gap-2 text-[10px] text-slate-600"><LockKeyhole size={12} /> Zero-cloud egress by default <span className="mx-1 h-1 w-1 rounded-full bg-slate-700" /> NVIDIA black / emerald control plane</div>
      </section>
      <section className="flex min-h-screen items-center justify-center px-6 py-10">
        <div className="w-full max-w-[390px] animate-in">
          <div className="mb-8 lg:hidden"><div className="flex items-center gap-3"><div className="grid h-9 w-9 place-items-center rounded-lg border border-[#76B900]/30 bg-[#76B900]/10 font-bold text-[#76B900]">S/</div><span className="font-semibold">Sovereign Workbench</span></div></div>
          <div className="mono text-[9px] uppercase tracking-[.2em] text-slate-500">Secure enclave access</div>
          <h2 className="mt-3 text-2xl font-semibold tracking-tight">{mode === "login" ? "Welcome back" : "Create your account"}</h2>
          <p className="mt-2 text-xs leading-5 text-slate-500">{mode === "login" ? "Sign in with your local workbench credentials." : "Create a local Analyst account with a strong password."}</p>
          <div className="mt-7 flex rounded-lg border border-white/[.07] bg-white/[.025] p-1">
            <button onClick={() => { setMode("login"); setError(""); }} className={`flex-1 rounded-md py-2 text-xs ${mode === "login" ? "bg-[#1B222A] text-white shadow" : "text-slate-500"}`}>Sign in</button>
            <button onClick={() => { setMode("register"); setError(""); }} className={`flex-1 rounded-md py-2 text-xs ${mode === "register" ? "bg-[#1B222A] text-white shadow" : "text-slate-500"}`}>Create account</button>
          </div>
          <form onSubmit={submit} className="mt-5 space-y-4">
            {mode === "register" && <Field label="Full name" value={fullName} onChange={setFullName} placeholder="Jordan Lee" required />}
            <Field label="Work email" value={email} onChange={setEmail} placeholder="you@company.com" type="email" icon={<Users size={14} />} required />
            <Field label="Password" value={password} onChange={setPassword} placeholder="••••••••••••" type="password" icon={<KeyRound size={14} />} required />
            {mode === "register" && <div className="grid grid-cols-2 gap-2">{checks.map(([label, passed]) => <div key={label} className={`flex items-center gap-1.5 text-[10px] ${passed ? "text-[#A6E347]" : "text-slate-600"}`}><Check size={12} />{label}</div>)}</div>}
            {error && <div role="alert" className="rounded-lg border border-rose-400/20 bg-rose-500/[.07] px-3 py-2.5 text-xs text-rose-300">{error}</div>}
            <button disabled={loading} className="flex w-full items-center justify-center gap-2 rounded-lg bg-[#76B900] py-3 text-xs font-semibold text-[#071000] shadow-[0_6px_25px_rgba(118,185,0,.15)] transition hover:bg-[#8ad500] disabled:opacity-50">{loading ? "Please wait…" : mode === "login" ? "Sign in to workspace" : "Create Analyst account"}<ArrowRight size={14} /></button>
          </form>
          {mode === "login" && <div className="mt-5 rounded-lg border border-white/[.07] bg-white/[.025] p-3.5"><div className="mb-2 flex items-center gap-2 text-[10px] text-slate-400"><Sparkles size={13} className="text-[#A6E347]" /> Seeded demo accounts</div><div className="mono space-y-1 text-[9px] text-slate-500"><div>admin@sovereign.local · Admin@123456</div><div>analyst@sovereign.local · Analyst@123</div></div></div>}
          <div className="mt-8 flex justify-center gap-2 text-[10px] text-slate-600"><LockKeyhole size={12} /> PBKDF2 protected · Local identity store</div>
        </div>
      </section>
    </div>
  );
}

function ValueCard({ icon, title, detail }: { icon: ReactNode; title: string; detail: string }) {
  return <div className="rounded-xl border border-white/[.07] bg-[#0A0D12]/80 p-3.5"><div className="mb-3 text-[#A6E347]">{icon}</div><div className="text-[11px] font-medium">{title}</div><div className="mt-1 text-[9px] text-slate-600">{detail}</div></div>;
}

function Field({ label, value, onChange, placeholder, type = "text", icon, required }: {
  label: string; value: string; onChange: (value: string) => void; placeholder?: string;
  type?: string; icon?: ReactNode; required?: boolean;
}) {
  return <label className="block"><span className="mb-2 block text-[10px] font-medium text-slate-400">{label}</span><span className="flex items-center gap-2 rounded-lg border border-white/[.09] bg-[#0A0D12] px-3 py-2.5 focus-within:border-[#76B900]/40">{icon && <span className="text-slate-600">{icon}</span>}<input type={type} required={required} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} className="w-full bg-transparent text-xs text-slate-100 outline-none placeholder:text-slate-700" /></span></label>;
}

function PageHeading({ eyebrow, title, description, actions }: { eyebrow: string; title: string; description: string; actions?: ReactNode }) {
  return <div className="mb-7 flex flex-wrap items-end justify-between gap-4"><div><div className="mono mb-2 text-[9px] uppercase tracking-[.2em] text-slate-600">{eyebrow}</div><h1 className="text-[26px] font-semibold tracking-[-.035em] text-slate-100">{title}</h1><p className="mt-1.5 text-xs text-slate-500">{description}</p></div>{actions}</div>;
}

function Dashboard({ user, firstName, status, setWorkspace }: { user: User; firstName: string; status: Status; setWorkspace: (value: string) => void }) {
  const [stats, setStats] = useState({ conversations: 0, documents: 0, audit: 0 });
  const [timeline, setTimeline] = useState<{ time: string; activity: number; security: number }[]>([]);
  useEffect(() => {
    Promise.all([
      api<{ conversations: Conversation[] }>("/api/v1/conversations"),
      api<{ documents: DocumentItem[] }>("/api/v1/documents"),
      api<{ events: AuditEvent[] }>("/api/v1/admin/audit?limit=250").catch(() => ({ events: [] })),
    ]).then(([conversations, documents, audit]) => {
      setStats({ conversations: conversations.conversations.length, documents: documents.documents.length, audit: audit.events.length });
      const grouped = new Map<string, { time: string; activity: number; security: number }>();
      audit.events.forEach((event) => {
        const key = new Date(event.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
        const row = grouped.get(key) || { time: key, activity: 0, security: 0 };
        row.activity += 1;
        if (/security|login_failed|locked|blocked|audit/i.test(event.action)) row.security += 1;
        grouped.set(key, row);
      });
      setTimeline(Array.from(grouped.values()).slice(-8));
    }).catch(() => undefined);
  }, []);
  const cards = [
    { label: "Active workspaces", value: "06", note: "Governed modules", icon: Network },
    { label: "Conversations", value: String(stats.conversations).padStart(2, "0"), note: "Local & encrypted", icon: MessageSquare },
    { label: "Indexed documents", value: String(stats.documents).padStart(2, "0"), note: "Chunked for retrieval", icon: Database },
    { label: "Audit records", value: stats.audit.toLocaleString(), note: "Hash-chain protected", icon: ShieldCheck },
  ];
  const launch = [
    ["Sovereign Chat", "Private local assistant", "chat", MessageSquare],
    ["Agent Orchestration", "Run a governed multi-step mission", "agents", Workflow],
    ["Vision Studio", "Inspect an industrial image", "vision", Eye],
    ["Knowledge Vault", "Search trusted local documents", "vault", Database],
  ] as const;
  return <div className="animate-in">
    <PageHeading eyebrow="COMMAND / OVERVIEW" title={`Hi, ${firstName}`} description={`Your private enclave is ready, ${user.role.toLowerCase()}. Review runtime signals and continue your work.`}
      actions={<span className={`flex items-center gap-2 rounded-full border px-3 py-2 text-[10px] ${status.ollama_online || status.cloud_api_configured ? "border-[#76B900]/20 bg-[#76B900]/[.06] text-[#A6E347]" : "border-amber-400/20 bg-amber-400/[.05] text-amber-200"}`}><span className={`h-1.5 w-1.5 rounded-full ${status.ollama_online || status.cloud_api_configured ? "bg-[#76B900]" : "bg-amber-400"}`} />{status.ollama_online ? "Local inference online" : status.cloud_api_configured ? "Open-weight API ready" : "Interactive simulation"} · {status.zero_egress ? "zero egress" : "cloud mode"}</span>} />
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{cards.map((card) => { const Icon = card.icon; return <div key={card.label} className="panel panel-hover rounded-xl p-4"><div className="flex items-start justify-between"><div className="text-[10px] text-slate-500">{card.label}</div><Icon size={15} className="text-slate-600" /></div><div className="mt-4 flex items-end justify-between"><div className="text-2xl font-semibold tracking-tight">{card.value}</div><div className="mono text-[9px] text-slate-600">{card.note}</div></div></div>; })}</div>
    <div className="mt-4 grid gap-4 xl:grid-cols-[1.4fr_.8fr]">
      <div className="panel rounded-xl p-5"><div className="flex items-start justify-between"><div><h2 className="text-sm font-semibold">Activity & security events</h2><p className="mt-1 text-[10px] text-slate-600">Recent governance events across your enclave</p></div><div className="flex gap-3 text-[9px] text-slate-500"><span className="flex items-center gap-1.5"><i className="h-1.5 w-1.5 rounded-full bg-[#76B900]" /> Activity</span><span className="flex items-center gap-1.5"><i className="h-1.5 w-1.5 rounded-full bg-sky-400" /> Security</span></div></div>
        <div className="mt-5 h-[210px]">{timeline.length ? <ResponsiveContainer width="100%" height="100%"><AreaChart data={timeline}><defs><linearGradient id="act" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#76B900" stopOpacity={.23} /><stop offset="100%" stopColor="#76B900" stopOpacity={0} /></linearGradient></defs><CartesianGrid stroke="#ffffff0b" vertical={false} /><XAxis dataKey="time" tick={{ fill: "#64707b", fontSize: 9 }} axisLine={false} tickLine={false} /><YAxis tick={{ fill: "#64707b", fontSize: 9 }} axisLine={false} tickLine={false} width={24} /><Tooltip contentStyle={{ background: "#11161c", border: "1px solid #ffffff15", borderRadius: 8, fontSize: 10 }} /><Area type="monotone" dataKey="activity" stroke="#76B900" fill="url(#act)" strokeWidth={2} /><Area type="monotone" dataKey="security" stroke="#38bdf8" fill="transparent" strokeWidth={1.5} /></AreaChart></ResponsiveContainer> : <div className="grid h-full place-items-center text-xs text-slate-600">Activity will appear as you use the workbench.</div>}</div>
      </div>
      <div className="panel rounded-xl p-5"><div className="flex items-center justify-between"><div><h2 className="text-sm font-semibold">Runtime telemetry</h2><p className="mt-1 text-[10px] text-slate-600">Live host resource snapshot</p></div><Activity size={15} className="text-[#A6E347]" /></div>
        <ProgressMetric label="CPU utilization" value={status.hardware.cpu_percent} display={`${status.hardware.cpu_percent.toFixed(1)}%`} icon={<Cpu size={13} />} />
        <ProgressMetric label="Memory utilization" value={status.hardware.ram_percent} display={`${status.hardware.ram_used_gb.toFixed(1)} / ${status.hardware.ram_total_gb.toFixed(1)} GB`} icon={<HardDrive size={13} />} />
        <div className="mt-4 grid grid-cols-2 gap-2"><div className="rounded-lg border border-white/[.06] bg-white/[.02] p-3"><div className="text-[9px] text-slate-600">SECURITY SCORE</div><div className="mt-1 text-lg font-semibold text-[#A6E347]">{status.security_score}<span className="text-[10px] text-slate-600"> / 100</span></div></div><div className="rounded-lg border border-white/[.06] bg-white/[.02] p-3"><div className="text-[9px] text-slate-600">EGRESS POLICY</div><div className="mt-2 flex items-center gap-1.5 text-[10px] text-slate-300"><Shield size={12} className="text-[#76B900]" />{status.zero_egress ? "Enforced" : "Cloud showcase"}</div></div></div>
      </div>
    </div>
    <div className="mb-3 mt-7 flex items-center justify-between"><div><h2 className="text-sm font-semibold">Quick launch</h2><p className="mt-1 text-[10px] text-slate-600">Pick up where your team left off</p></div><button onClick={() => setWorkspace("security")} className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-[#A6E347]">Governance <ArrowRight size={12} /></button></div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{launch.map(([title, detail, id, Icon]) => <button key={id} onClick={() => setWorkspace(id)} className="panel panel-hover group rounded-xl p-4 text-left"><div className="flex items-center justify-between"><span className="grid h-8 w-8 place-items-center rounded-lg border border-white/[.07] bg-white/[.03] text-slate-400 group-hover:text-[#A6E347]"><Icon size={15} /></span><ArrowRight size={14} className="text-slate-700 transition group-hover:translate-x-1 group-hover:text-[#76B900]" /></div><div className="mt-4 text-xs font-medium">{title}</div><div className="mt-1 text-[10px] text-slate-600">{detail}</div></button>)}</div>
  </div>;
}

function ProgressMetric({ label, value, display, icon }: { label: string; value: number; display: string; icon: ReactNode }) {
  const width = Math.min(100, Math.max(2, value));
  return <div className="mt-5"><div className="mb-2 flex items-center justify-between"><span className="flex items-center gap-2 text-[10px] text-slate-400">{icon}{label}</span><span className="mono text-[10px] text-slate-300">{display}</span></div><div className="h-1.5 overflow-hidden rounded-full bg-white/[.06]"><div className="h-full rounded-full bg-gradient-to-r from-[#5e9500] to-[#9bdd25] transition-all duration-700" style={{ width: `${width}%` }} /></div></div>;
}

function MarkdownMessage({ content }: { content: string }) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
    code({ children, className, ...props }) {
      const match = /language-(\w+)/.exec(className || "");
      if (!match) return <code className="rounded bg-white/[.08] px-1 py-0.5 text-[#b8e986]" {...props}>{children}</code>;
      return <CodeBlock language={match[1]} source={String(children).replace(/\n$/, "")} />;
    },
    p({ children }) { return <p className="my-2 leading-6 text-slate-300">{children}</p>; },
    ul({ children }) { return <ul className="my-2 list-disc space-y-1 pl-5 text-slate-300">{children}</ul>; },
    h1({ children }) { return <h1 className="my-3 text-lg font-semibold text-slate-100">{children}</h1>; },
    h2({ children }) { return <h2 className="my-3 text-base font-semibold text-slate-100">{children}</h2>; },
  }}>{content}</ReactMarkdown>;
}

function CodeBlock({ language, source }: { language: string; source: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch {
      setCopied(false);
    }
  };
  return <div className="my-3 overflow-hidden rounded-lg border border-white/[.08] bg-[#080B0F]"><div className="flex items-center justify-between border-b border-white/[.06] px-3 py-2"><span className="mono text-[8px] uppercase text-slate-600">{language}</span><button type="button" onClick={() => void copy()} className="flex items-center gap-1 text-[8px] text-slate-500 hover:text-[#A6E347]">{copied ? <Check size={11} /> : <Copy size={11} />}{copied ? "Copied" : "Copy"}</button></div><SyntaxHighlighter language={language} style={oneDark} customStyle={{ margin: 0, padding: "12px", background: "transparent", fontSize: "11px", lineHeight: "1.6" }}>{source}</SyntaxHighlighter></div>;
}

function ChatWorkspace({ model, simulation, notify }: { model: string; simulation: boolean; notify: (message: string) => void }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState("");
  const [prompt, setPrompt] = useState("");
  const [attachment, setAttachment] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [drawer, setDrawer] = useState(true);
  const [redactionMap, setRedactionMap] = useState<Record<string, number>>({});
  const [security, setSecurity] = useState<{ risk: string; score: number } | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const reload = useCallback(async () => {
    const data = await api<{ conversations: Conversation[] }>("/api/v1/conversations");
    setConversations(data.conversations);
    if (!activeId && data.conversations[0]) setActiveId(data.conversations[0].id);
  }, [activeId]);
  useEffect(() => { void reload().catch(() => undefined); }, [reload]);
  const active = conversations.find((item) => item.id === activeId);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [active?.messages.length, loading]);

  const createConversation = async () => {
    const created = await api<{ id: string }>("/api/v1/conversations", { method: "POST", body: JSON.stringify({ title: "New conversation" }) });
    setActiveId(created.id);
    await reload();
  };
  const removeConversation = async () => {
    if (!activeId) return;
    await api(`/api/v1/conversations/${activeId}`, { method: "DELETE" });
    setActiveId("");
    await reload();
  };
  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (!prompt.trim() || loading) return;
    const text = prompt.trim();
    setPrompt("");
    setLoading(true);
    setSecurity(null);
    setRedactionMap({});
    try {
      const form = new FormData();
      form.set("prompt", text);
      if (activeId) form.set("conversation_id", activeId);
      form.set("model", model);
      form.set("simulation_mode", String(simulation));
      if (attachment) form.set("attachment", attachment);
      setAttachment(null);
      const response = await fetch("/api/v1/chat/stream", { method: "POST", body: form, credentials: "include" });
      if (!response.ok) {
        const payload = await response.json();
        const detail = payload.detail;
        if (detail?.security) setSecurity(detail.security);
        throw new Error(typeof detail === "string" ? detail : detail?.message || "Chat request failed.");
      }
      const reader = response.body?.getReader();
      if (!reader) throw new Error("Streaming is not supported by this browser.");
      const decoder = new TextDecoder();
      let buffer = "";
      let assistantText = "";
      let currentConversation = activeId;
      const upsertAssistant = (content: string) => {
        setConversations((old) => old.map((item) => item.id === currentConversation
          ? { ...item, messages: [...item.messages.filter((message) => !message.streaming), { role: "assistant", content, streaming: true }] }
          : item));
      };
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const eventName = block.split("\n").find((line) => line.startsWith("event:"))?.slice(6).trim();
          const dataLine = block.split("\n").find((line) => line.startsWith("data:"))?.slice(5).trim();
          if (dataLine) {
            const data = JSON.parse(dataLine);
            if (eventName === "meta") {
              currentConversation = data.conversation_id;
              setActiveId(currentConversation);
              setSecurity(data.security);
              setRedactionMap(data.pii_redactions || {});
              setConversations((old) => old.some((item) => item.id === currentConversation) ? old : [{ id: currentConversation, title: text.slice(0, 60), messages: [], updated_at: new Date().toISOString() }, ...old]);
              setConversations((old) => old.map((item) => item.id === currentConversation ? { ...item, messages: [...item.messages, { role: "user", content: text, security: data.security, pii_redactions: data.pii_redactions, exif_stripped: data.exif_stripped }] } : item));
            } else if (eventName === "token") {
              assistantText += data.text;
              upsertAssistant(assistantText);
            } else if (eventName === "error") {
              throw new Error(data.message);
            }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
      await reload();
    } catch (issue) {
      notify(issue instanceof Error ? issue.message : "Chat request failed.");
    } finally { setLoading(false); }
  };
  return <div className="animate-in">
    <PageHeading eyebrow="WORKSPACES / ASSISTANT" title="Sovereign Chat" description="A private, persistent conversation with local streaming inference." actions={<div className="flex gap-2"><button onClick={() => setDrawer(!drawer)} className="icon-button" title="Toggle history"><Menu size={15} /></button><button onClick={removeConversation} disabled={!activeId} className="icon-button" title="Delete conversation"><Trash2 size={15} /></button><button onClick={() => void createConversation()} className="primary-button"><Plus size={14} /> New chat</button></div>} />
    <div className="panel flex h-[calc(100vh-190px)] min-h-[530px] overflow-hidden rounded-2xl">
      {drawer && <aside className="hidden w-[225px] shrink-0 border-r border-white/[.07] bg-black/10 p-3 md:block"><div className="mb-3 flex items-center justify-between px-1"><span className="mono text-[9px] uppercase tracking-[.16em] text-slate-600">History</span><button onClick={() => void createConversation()} className="text-slate-600 hover:text-[#A6E347]"><Plus size={14} /></button></div><div className="scrollbar max-h-[calc(100%-32px)] space-y-1 overflow-y-auto">{conversations.map((item) => <button key={item.id} onClick={() => setActiveId(item.id)} className={`w-full rounded-lg px-2.5 py-2 text-left text-[10px] ${activeId === item.id ? "bg-white/[.06] text-slate-100" : "text-slate-500 hover:bg-white/[.03] hover:text-slate-300"}`}><div className="truncate">{item.title || "New conversation"}</div><div className="mt-1 text-[9px] text-slate-700">{new Date(item.updated_at).toLocaleDateString()}</div></button>)}</div></aside>}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-between border-b border-white/[.06] px-5 py-3"><div><div className="text-[11px] font-medium">{active?.title || "New conversation"}</div><div className="mt-1 flex items-center gap-2 text-[9px] text-slate-600"><span className="flex items-center gap-1"><span className="h-1 w-1 rounded-full bg-[#76B900]" />{simulation ? "Sovereign Simulation" : "Live inference"}</span><span>·</span><span>{model}</span></div></div><div className="flex gap-1.5"><VerdictPill value={security} /><span className="rounded-md border border-white/[.07] px-2 py-1 text-[9px] text-slate-500">PII shield · {Object.values(redactionMap).reduce((sum, count) => sum + count, 0)} entities scrubbed</span></div></div>
        <div className="scrollbar flex-1 space-y-5 overflow-y-auto px-5 py-5">
          {!active?.messages?.length && <div className="grid h-full min-h-[300px] place-items-center"><div className="max-w-sm text-center"><div className="mx-auto grid h-12 w-12 place-items-center rounded-2xl border border-[#76B900]/20 bg-[#76B900]/[.07] text-[#A6E347]"><Sparkles size={20} /></div><h2 className="mt-4 text-base font-medium">What would you like to work on?</h2><p className="mt-2 text-xs leading-5 text-slate-600">Ask a question, attach a file, or explore a local operational procedure.</p><div className="mt-5 flex flex-wrap justify-center gap-2">{["Summarize incident response SOP", "Review an operational change", "Explain local data handling"].map((item) => <button key={item} onClick={() => setPrompt(item)} className="rounded-full border border-white/[.07] px-3 py-2 text-[9px] text-slate-500 hover:border-[#76B900]/25 hover:text-slate-300">{item}</button>)}</div></div></div>}
          {(active?.messages || []).map((message, index) => <div key={message.id || `${message.role}-${index}`} className={`flex gap-3 ${message.role === "user" ? "justify-end" : ""}`}><div className={`flex max-w-[88%] gap-3 ${message.role === "user" ? "flex-row-reverse" : ""}`}><div className={`mt-1 grid h-7 w-7 shrink-0 place-items-center rounded-lg ${message.role === "user" ? "bg-white/[.06] text-slate-400" : "bg-[#76B900]/10 text-[#A6E347]"}`}>{message.role === "user" ? <Users size={13} /> : <Bot size={14} />}</div><div className={`min-w-0 rounded-xl px-4 py-3 text-[12px] ${message.role === "user" ? "border border-white/[.06] bg-white/[.035]" : "bg-transparent"}`}><div className="mb-2 flex flex-wrap items-center gap-1.5"><span className="text-[9px] font-medium text-slate-500">{message.role === "user" ? "YOU" : "SOVEREIGN AI"}</span>{message.security && <VerdictPill value={message.security} />}{message.pii_redactions && Object.values(message.pii_redactions).some(Boolean) && <span className="rounded bg-sky-400/[.08] px-1.5 py-0.5 text-[8px] text-sky-300">PII scrubbed</span>}{message.exif_stripped && <span className="rounded bg-slate-500/[.1] px-1.5 py-0.5 text-[8px] text-slate-400">EXIF stripped</span>}</div><MarkdownMessage content={message.content} /></div></div></div>)}
          {loading && !active?.messages?.some((message) => message.streaming) && <div className="flex items-center gap-2 text-[10px] text-slate-600"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#76B900]" />Connecting to local inference…</div>}
          <div ref={endRef} />
        </div>
        <form onSubmit={send} className="border-t border-white/[.07] p-4">
          {attachment &&           <div className="mb-2 inline-flex items-center gap-2 rounded-lg border border-white/[.08] bg-white/[.03] px-2.5 py-1.5 text-[9px] text-slate-400"><FileText size={12} />{attachment.name}<button type="button" onClick={() => setAttachment(null)}><X size={12} /></button>{/\.(png|jpe?g|webp)$/i.test(attachment.name) && <span className="text-slate-600">EXIF removed before inference</span>}</div>}
          <div className="flex items-end gap-2 rounded-xl border border-white/[.09] bg-[#090C10] p-2 focus-within:border-[#76B900]/30"><label className="grid h-8 w-8 shrink-0 cursor-pointer place-items-center rounded-lg text-slate-600 hover:bg-white/[.05] hover:text-slate-300"><Upload size={15} /><input type="file" className="hidden" onChange={(event) => setAttachment(event.target.files?.[0] || null)} /></label><textarea rows={2} value={prompt} onChange={(event) => setPrompt(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.closest("form")?.requestSubmit(); } }} placeholder="Message your private assistant…" className="max-h-32 min-h-8 flex-1 resize-y bg-transparent px-1 py-1.5 text-xs leading-5 outline-none placeholder:text-slate-700" /><button disabled={!prompt.trim() || loading} className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[#76B900] text-[#081000] disabled:opacity-30"><Send size={14} /></button></div>
          <div className="mt-2 flex justify-between px-1 text-[8px] text-slate-700"><span>Shift + Enter for a new line · Inputs are processed locally unless a cloud API is configured.</span><span className="mono">SSE STREAM</span></div>
        </form>
      </div>
    </div>
  </div>;
}

function VerdictPill({ value }: { value: { risk: string; score: number } | null }) {
  if (!value) return null;
  const colors = value.risk === "HIGH" ? "border-rose-400/20 bg-rose-500/[.07] text-rose-300" : value.risk === "MEDIUM" ? "border-amber-400/20 bg-amber-500/[.07] text-amber-200" : "border-[#76B900]/20 bg-[#76B900]/[.06] text-[#A6E347]";
  return <span className={`rounded border px-1.5 py-0.5 text-[8px] ${colors}`}>FIREWALL · {value.risk} {value.score}</span>;
}

function HighlightedExcerpt({ text, query }: { text: string; query: string }) {
  const terms = Array.from(new Set(query.match(/\w+/g) || [])).filter(Boolean);
  if (!terms.length) return <p className="text-[10px] leading-5 text-slate-400">{text}</p>;
  const escaped = terms.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = new RegExp(`(${escaped.join("|")})`, "gi");
  return <p className="text-[10px] leading-5 text-slate-400">{text.split(pattern).map((part, index) => (
    terms.some((term) => term.toLowerCase() === part.toLowerCase())
      ? <mark key={index} className="rounded bg-[#76B900]/20 px-0.5 text-[#C2EC88]">{part}</mark>
      : part
  ))}</p>;
}

function AgentsWorkspace({ model, simulation, notify }: { model: string; simulation: boolean; notify: (message: string) => void }) {
  const [prompt, setPrompt] = useState("");
  const [stages, setStages] = useState<Stage[]>([]);
  const [reports, setReports] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const run = async () => {
    if (!prompt.trim()) return;
    setRunning(true); setStages([]); setReports({});
    try {
      const result = await api<{ stages: Stage[]; reports: Record<string, string> }>("/api/v1/agents/run", { method: "POST", body: JSON.stringify({ prompt, model, simulation_mode: simulation }) });
      setStages(result.stages); setReports(result.reports); notify("Mission completed with a compliance report.");
    } catch (error) { notify(error instanceof Error ? error.message : "Mission failed."); }
    finally { setRunning(false); }
  };
  const names = ["Planner", "Knowledge RAG", "Code Synthesis", "Compliance Critic"];
  return <div className="animate-in"><PageHeading eyebrow="WORKSPACES / MULTI-AGENT" title="Agent Orchestration" description="A governed four-stage mission pipeline with auditable outputs." actions={<span className="rounded-full border border-white/[.07] px-3 py-1.5 text-[9px] text-slate-500"><Bot size={12} className="mr-1.5 inline" />{model}</span>} />
    <div className="panel rounded-2xl p-5"><label className="mb-2 block text-[10px] text-slate-500">Mission objective</label><textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} rows={3} placeholder="Describe the question or operational objective for the agent team…" className="w-full resize-y rounded-xl border border-white/[.07] bg-[#090C10] p-4 text-xs leading-6 outline-none placeholder:text-slate-700 focus:border-[#76B900]/30" /><div className="mt-3 flex items-center justify-between"><div className="flex items-center gap-2 text-[9px] text-slate-600"><ShieldCheck size={13} className="text-[#76B900]" /> Firewall checks the objective before orchestration.</div><button disabled={running || !prompt.trim()} onClick={() => void run()} className="primary-button">{running ? <><span className="h-3 w-3 animate-spin rounded-full border border-[#071000] border-t-transparent" /> Running pipeline</> : <><Zap size={14} /> Run mission</>}</button></div></div>
    <div className="panel mt-4 rounded-2xl p-5"><div className="mb-6 flex items-center justify-between"><div><h2 className="text-sm font-semibold">Mission pipeline</h2><p className="mt-1 text-[10px] text-slate-600">Sequential stages with local evidence flow</p></div><span className="mono text-[9px] text-slate-600">{stages.length ? `${stages.length} / 4 COMPLETE` : running ? "IN PROGRESS" : "READY"}</span></div><div className="relative grid gap-3 md:grid-cols-4">{names.map((name, index) => { const stage = stages[index]; const pending = running && index === stages.length; const Icon = [Sparkles, Database, Code2, ShieldCheck][index]; return <div key={name} className={`relative rounded-xl border p-4 transition ${stage ? "border-[#76B900]/25 bg-[#76B900]/[.045]" : pending ? "border-[#76B900]/25 bg-white/[.03]" : "border-white/[.07] bg-white/[.015]"}`}><div className="flex items-center justify-between"><div className={`grid h-8 w-8 place-items-center rounded-lg ${stage || pending ? "bg-[#76B900]/10 text-[#A6E347]" : "bg-white/[.04] text-slate-600"}`}><Icon size={15} /></div>{stage ? <span className="mono text-[9px] text-[#A6E347]">{stage.latency_ms}ms</span> : pending ? <span className="h-3 w-3 animate-spin rounded-full border border-[#76B900] border-t-transparent" /> : <span className="mono text-[9px] text-slate-700">0ms</span>}</div><div className="mt-4 text-[11px] font-medium">{name}</div><div className="mt-1 text-[9px] text-slate-600">{["Decompose mission", "Ground in local SOPs", "Synthesize an answer", "Review policy & safety"][index]}</div>{index < 3 && <ArrowRight className="absolute -right-3 top-1/2 z-10 hidden -translate-y-1/2 text-slate-700 md:block" size={14} />}</div>; })}</div></div>
    {!!stages.length && <div className="mt-4"><div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-semibold">Stage outputs</h2><div className="flex gap-2"><button onClick={() => downloadFile("sovereign-report.json", reports.json, "application/json")} className="secondary-button"><ArrowDownToLine size={12} /> JSON</button><button onClick={() => downloadFile("sovereign-report.md", reports.markdown)} className="secondary-button"><ArrowDownToLine size={12} /> Markdown</button><button onClick={() => downloadFile("sovereign-report.html", reports.html, "text/html")} className="secondary-button"><ArrowDownToLine size={12} /> HTML</button></div></div><div className="space-y-2">{stages.map((stage, index) => <div key={stage.name} className="panel overflow-hidden rounded-xl"><button onClick={() => setOpen(open === index ? null : index)} className="flex w-full items-center justify-between px-4 py-3 text-left"><div className="flex items-center gap-3"><span className="mono text-[9px] text-[#A6E347]">0{index + 1}</span><span className="text-[11px] font-medium">{stage.name}</span><span className="mono text-[9px] text-slate-600">{stage.latency_ms} ms</span></div><ChevronDown size={14} className={`text-slate-600 transition ${open === index ? "rotate-180" : ""}`} /></button>{open === index && <div className="border-t border-white/[.06] px-4 py-3 text-[11px] leading-6 text-slate-400"><MarkdownMessage content={stage.output} /></div>}</div>)}</div></div>}
  </div>;
}

function VisionWorkspace({ model, simulation, notify }: { model: string; simulation: boolean; notify: (message: string) => void }) {
  const [image, setImage] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [report, setReport] = useState("");
  const [loading, setLoading] = useState(false);
  const [exifStripped, setExifStripped] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const loadSample = async () => {
    try { const response = await fetch("/api/v1/vision/sample", { credentials: "include" }); if (!response.ok) throw new Error("Sample unavailable."); const blob = await response.blob(); const file = new File([blob], "industrial-schematic.png", { type: "image/png" }); setImage(file); setPreview(URL.createObjectURL(blob)); setReport(""); }
    catch (error) { notify(error instanceof Error ? error.message : "Could not load sample."); }
  };
  const analyze = async () => {
    if (!image) return;
    setLoading(true);
    const form = new FormData(); form.set("image", image); form.set("model", model); form.set("simulation_mode", String(simulation));
    try { const result = await api<{ report: string; preview: string }>("/api/v1/vision/analyze", { method: "POST", body: form }); setReport(result.report); setPreview(`data:image/png;base64,${result.preview}`); setExifStripped(true); notify("Vision inspection complete · EXIF metadata removed."); }
    catch (error) { notify(error instanceof Error ? error.message : "Vision analysis failed."); }
    finally { setLoading(false); }
  };
  const setFile = (file?: File) => { if (!file) return; setImage(file); setPreview(URL.createObjectURL(file)); setReport(""); setExifStripped(false); };
  return <div className="animate-in"><PageHeading eyebrow="WORKSPACES / MULTIMODAL" title="Vision Studio" description="Inspect operational imagery without retaining camera metadata." actions={<button onClick={() => void loadSample()} className="secondary-button"><FileImage size={13} /> Load industrial sample</button>} />
    <div className="grid gap-4 xl:grid-cols-[1.1fr_.9fr]">
      <div className="panel rounded-2xl p-5"><div className="mb-4 flex items-center justify-between"><div><h2 className="text-sm font-semibold">Image input</h2><p className="mt-1 text-[10px] text-slate-600">PNG, JPG, WEBP · max 20 MB</p></div>{image && <span className="flex items-center gap-1.5 rounded-full border border-[#76B900]/20 bg-[#76B900]/[.05] px-2.5 py-1 text-[9px] text-[#A6E347]"><ShieldCheck size={11} /> {exifStripped ? "EXIF Stripped" : "EXIF removed before inference"}</span>}</div>
        <button onClick={() => preview ? setZoomed(true) : fileInput.current?.click()} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); setFile(event.dataTransfer.files[0]); }} className="group relative grid min-h-[340px] w-full place-items-center overflow-hidden rounded-xl border border-dashed border-white/[.12] bg-[#090C10] hover:border-[#76B900]/35">{preview ? <img src={preview} alt="Selected inspection — click to zoom" className="max-h-[420px] max-w-full cursor-zoom-in object-contain" /> : <div className="text-center"><div className="mx-auto grid h-12 w-12 place-items-center rounded-xl border border-white/[.08] bg-white/[.03] text-slate-500 group-hover:text-[#A6E347]"><Upload size={18} /></div><div className="mt-4 text-xs text-slate-300">Drop an image or browse files</div><div className="mt-1 text-[10px] text-slate-600">Image metadata is stripped before model inference</div></div>}<input ref={fileInput} type="file" accept="image/*" className="hidden" onChange={(event) => setFile(event.target.files?.[0])} /></button>
        {image && <div className="mt-3 flex items-center justify-between rounded-lg border border-white/[.06] bg-white/[.02] px-3 py-2 text-[10px] text-slate-400"><span className="flex items-center gap-2"><FileImage size={13} />{image.name}</span><button onClick={() => { setImage(null); setPreview(""); }} className="text-slate-600 hover:text-rose-300"><X size={13} /></button></div>}
        <button onClick={() => void analyze()} disabled={!image || loading} className="primary-button mt-4 w-full justify-center">{loading ? "Analyzing…" : <><Radar size={14} /> Run private inspection</>}</button>
      </div>
      <div className="panel min-h-[430px] rounded-2xl p-5"><div className="flex items-center justify-between"><div><h2 className="text-sm font-semibold">Inspection report</h2><p className="mt-1 text-[10px] text-slate-600">Structured observations · {model}</p></div><ClipboardCheck size={15} className="text-slate-600" /></div>{report ? <div className="mt-5 rounded-xl border border-white/[.06] bg-black/20 p-4"><MarkdownMessage content={report} /></div> : <div className="grid min-h-[330px] place-items-center text-center"><div><div className="mx-auto grid h-10 w-10 place-items-center rounded-xl bg-white/[.035] text-slate-600"><Eye size={16} /></div><div className="mt-3 text-xs text-slate-500">No inspection yet</div><div className="mt-1 text-[10px] text-slate-700">Upload an image or load the sample schematic.</div></div></div>}</div>
    </div>
    {zoomed && preview && <div onClick={() => setZoomed(false)} className="fixed inset-0 z-50 grid cursor-zoom-out place-items-center bg-black/90 p-8"><button onClick={() => setZoomed(false)} className="icon-button absolute right-5 top-5"><X size={15} /></button><img src={preview} alt="Zoomed inspection" className="max-h-full max-w-full object-contain" /></div>}
  </div>;
}

function VaultWorkspace({ model, simulation, notify }: { model: string; simulation: boolean; notify: (message: string) => void }) {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [query, setQuery] = useState("");
  const [answer, setAnswer] = useState("");
  const [sources, setSources] = useState<{ citation: string; filename: string; content: string; score: number }[]>([]);
  const [tab, setTab] = useState<"python" | "sql">("python");
  const [source, setSource] = useState("SELECT title, filename FROM documents;");
  const [validation, setValidation] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = useCallback(async () => { const data = await api<{ documents: DocumentItem[] }>("/api/v1/documents"); setDocuments(data.documents); }, []);
  useEffect(() => { void refresh().catch(() => undefined); }, [refresh]);
  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    const form = new FormData(); Array.from(files).forEach((file) => form.append("files", file));
    setBusy(true);
    try { const result = await api<{ indexed: { filename: string }[] }>("/api/v1/documents", { method: "POST", body: form }); notify(`Indexed ${result.indexed.length} document(s) with PII redaction.`); await refresh(); }
    catch (error) { notify(error instanceof Error ? error.message : "Indexing failed."); }
    finally { setBusy(false); }
  };
  const loadSample = async () => { try { const result = await api<{ added: string[] }>("/api/v1/rag/sample-corpus", { method: "POST" }); notify(`${result.added.length} sample SOPs added.`); await refresh(); } catch (error) { notify(error instanceof Error ? error.message : "Sample corpus failed."); } };
  const ask = async () => { if (!query.trim()) return; setBusy(true); try { const result = await api<{ answer: string; sources: typeof sources }>("/api/v1/rag/query", { method: "POST", body: JSON.stringify({ query, model, simulation_mode: simulation }) }); setAnswer(result.answer); setSources(result.sources); } catch (error) { notify(error instanceof Error ? error.message : "RAG request failed."); } finally { setBusy(false); } };
  const validate = async () => { try { const result = await api<{ valid: boolean; message: string }>("/api/v1/sandbox/validate", { method: "POST", body: JSON.stringify({ kind: tab, source }) }); setValidation(`${result.valid ? "PASS" : "BLOCKED"} · ${result.message}`); } catch (error) { setValidation(error instanceof Error ? error.message : "Validation failed."); } };
  const remove = async (id: string) => { try { await api(`/api/v1/documents/${id}`, { method: "DELETE" }); await refresh(); notify("Document removed."); } catch (error) { notify(error instanceof Error ? error.message : "Could not remove document."); } };
  return <div className="animate-in"><PageHeading eyebrow="WORKSPACES / KNOWLEDGE" title="Knowledge Vault & Sandbox" description="Private indexed documents, grounded local search, and safe code validation." actions={<button onClick={() => void loadSample()} className="secondary-button"><Database size={13} /> Load sample SOP corpus</button>} />
    <div className="grid gap-4 xl:grid-cols-[.8fr_1.2fr]">
      <div className="panel rounded-2xl p-5"><div className="flex items-center justify-between"><div><h2 className="text-sm font-semibold">Local documents</h2><p className="mt-1 text-[10px] text-slate-600">{documents.length} indexed · overlapping chunks</p></div><label className="secondary-button cursor-pointer"><Upload size={13} /> Add files<input type="file" multiple accept=".txt,.pdf,.md,.csv" className="hidden" onChange={(event) => void upload(event.target.files)} /></label></div>
        <div onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); void upload(event.dataTransfer.files); }} className="mt-4 grid min-h-24 place-items-center rounded-xl border border-dashed border-white/[.1] bg-[#090C10] text-center"><div><Upload size={16} className="mx-auto text-slate-600" /><div className="mt-2 text-[10px] text-slate-500">Drop PDF, TXT, MD or CSV files here</div><div className="mt-1 text-[9px] text-slate-700">20 MB max · sensitive identifiers are redacted during indexing</div></div></div>
        <div className="scrollbar mt-4 max-h-[320px] space-y-2 overflow-y-auto">{documents.map((doc) => <div key={doc.id} className="flex items-center gap-3 rounded-xl border border-white/[.06] bg-white/[.02] p-3"><div className="grid h-8 w-8 place-items-center rounded-lg bg-white/[.04] text-slate-500"><FileText size={14} /></div><div className="min-w-0 flex-1"><div className="truncate text-[10px] font-medium text-slate-300">{doc.filename}</div><div className="mt-1 mono text-[8px] text-slate-600">{doc.chunk_count} chunks · {Math.ceil(doc.size_bytes / 1024)} KB</div></div><button onClick={() => void remove(doc.id)} className="text-slate-700 hover:text-rose-300"><Trash2 size={13} /></button></div>)}</div>
      </div>
      <div className="panel rounded-2xl p-5"><div className="flex items-center justify-between"><div><h2 className="text-sm font-semibold">Grounded RAG search</h2><p className="mt-1 text-[10px] text-slate-600">BM25-ranked chunks with citations to source excerpts</p></div><span className="mono text-[9px] text-slate-600">LOCAL RAG</span></div>
        <div className="mt-4 flex gap-2"><input value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => event.key === "Enter" && void ask()} placeholder="Ask a question about your indexed SOPs…" className="min-w-0 flex-1 rounded-lg border border-white/[.08] bg-[#090C10] px-3 py-2.5 text-[11px] outline-none focus:border-[#76B900]/30" /><button onClick={() => void ask()} disabled={busy || !query.trim()} className="primary-button"><Search size={13} /> Search</button></div>
        {answer && <div className="mt-4 rounded-xl border border-white/[.06] bg-black/20 p-4"><div className="mb-2 text-[9px] uppercase tracking-wider text-[#A6E347]">Grounded answer</div><MarkdownMessage content={answer} /></div>}
        {!!sources.length && <div className="mt-3 space-y-2">{sources.map((item) => <div key={item.citation} className="rounded-lg border border-white/[.06] bg-white/[.02] p-3"><div className="mb-1 flex items-center justify-between"><span className="mono text-[9px] text-[#A6E347]">{item.citation} · {item.filename}</span><span className="mono text-[8px] text-slate-600">BM25 {item.score}</span></div><HighlightedExcerpt text={item.content} query={query} /></div>)}</div>}
        <div className="mt-5 border-t border-white/[.06] pt-4"><div className="mb-3 flex items-center justify-between"><div><h3 className="text-xs font-medium">Safe code sandbox</h3><p className="mt-1 text-[9px] text-slate-600">Static parsing only · submitted code is never executed</p></div><div className="flex rounded-lg border border-white/[.07] p-0.5">{(["python", "sql"] as const).map((value) => <button key={value} onClick={() => { setTab(value); setSource(value === "python" ? "value = 1\nprint(value)" : "SELECT title, filename FROM documents;"); setValidation(""); }} className={`rounded px-2.5 py-1 text-[9px] ${tab === value ? "bg-white/[.08] text-slate-200" : "text-slate-600"}`}>{value.toUpperCase()}</button>)}</div></div><textarea value={source} onChange={(event) => setSource(event.target.value)} rows={4} spellCheck={false} className="mono w-full rounded-lg border border-white/[.07] bg-[#090C10] p-3 text-[10px] leading-5 text-slate-300 outline-none focus:border-[#76B900]/25" /><div className="mt-2 flex items-center justify-between"><span className={`text-[9px] ${validation.startsWith("PASS") ? "text-[#A6E347]" : "text-amber-300"}`}>{validation}</span><button onClick={() => void validate()} className="secondary-button"><Terminal size={12} /> Validate safely</button></div></div>
      </div>
    </div>
  </div>;
}

function SecurityWorkspace({ user, notify }: { user: User; notify: (message: string) => void }) {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [policy, setPolicy] = useState<Record<string, boolean>>({});
  const [verified, setVerified] = useState<{ verified: boolean; event_id?: number; records_checked: number } | null>(null);
  const [search, setSearch] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [newUser, setNewUser] = useState({ email: "", full_name: "", password: "", role: "Analyst" });
  const [loading, setLoading] = useState(false);
  const refresh = useCallback(async () => {
    const audit = await api<{ events: AuditEvent[] }>("/api/v1/admin/audit?limit=1000");
    setEvents(audit.events);
    if (user.role === "Admin") {
      const [people, guards] = await Promise.all([api<{ users: User[] }>("/api/v1/admin/users"), api<{ policy: Record<string, boolean> }>("/api/v1/admin/guardrails")]);
      setUsers(people.users); setPolicy(guards.policy);
    }

  }, [user.role]);
  useEffect(() => { void refresh().catch((error) => notify(error instanceof Error ? error.message : "Could not load governance data.")); }, [refresh, notify]);
  const verify = async () => { try { const result = await api<typeof verified>("/api/v1/admin/audit/verify", { method: "POST" }); setVerified(result); notify(result?.verified ? "Hash chain verified · no tampered records." : `Integrity failure at event ${result?.event_id}.`); await refresh(); } catch (error) { notify(error instanceof Error ? error.message : "Ledger verification failed."); } };
  const updatePolicy = async (category: string, enabled: boolean) => { const next = { ...policy, [category]: enabled }; setPolicy(next); try { await api("/api/v1/admin/guardrails", { method: "PUT", body: JSON.stringify({ policy: next }) }); } catch (error) { notify(error instanceof Error ? error.message : "Could not save policy."); void refresh(); } };
  const createUser = async (event: FormEvent) => { event.preventDefault(); setLoading(true); try { await api("/api/v1/admin/users", { method: "POST", body: JSON.stringify(newUser) }); setShowCreate(false); setNewUser({ email: "", full_name: "", password: "", role: "Analyst" }); await refresh(); notify("Local user created."); } catch (error) { notify(error instanceof Error ? error.message : "Could not create user."); } finally { setLoading(false); } };
  const removeUser = async (id: number) => { try { await api(`/api/v1/admin/users/${id}`, { method: "DELETE" }); await refresh(); notify("User removed."); } catch (error) { notify(error instanceof Error ? error.message : "Could not remove user."); } };
  const filtered = events.filter((event) => `${event.username} ${event.action} ${event.role} ${event.details_json}`.toLowerCase().includes(search.toLowerCase()));
  const categories = ["AADHAAR_ID", "PAN_CARD", "EMAIL_ADDRESS", "PHONE_NUMBER", "IPV4_ADDRESS", "SECRET_KEY", "CREDIT_CARD"];
  return <div className="animate-in"><PageHeading eyebrow="GOVERNANCE / ZERO TRUST" title="Security, Audit & Users" description="Cryptographic integrity, access governance, and configurable PII guardrails." />
    <div className={`mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 ${verified?.verified ? "border-[#76B900]/30 bg-[#76B900]/[.06]" : "border-white/[.08] bg-[#0E1218]"}`}><div className="flex items-center gap-3"><div className={`grid h-9 w-9 place-items-center rounded-lg ${verified?.verified ? "bg-[#76B900]/15 text-[#A6E347]" : "bg-white/[.05] text-slate-400"}`}><ShieldCheck size={17} /></div><div><div className="text-xs font-semibold">{verified?.verified ? "VERIFIED · 0 tampered records" : verified ? `INTEGRITY FAILURE · event ${verified.event_id}` : "Hash-chained audit ledger"}</div><div className="mt-1 text-[9px] text-slate-500">{verified ? `${verified.records_checked} records checked` : "SHA-256 chained event history · verify before export"}</div></div></div><button onClick={() => void verify()} className="primary-button"><ShieldCheck size={13} /> Verify hash chain</button></div>
    <div className="grid gap-4 xl:grid-cols-[1.3fr_.7fr]">
      <div className="panel overflow-hidden rounded-2xl"><div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[.06] p-4"><div><h2 className="text-sm font-semibold">Audit events</h2><p className="mt-1 text-[9px] text-slate-600">{filtered.length} events · read-only log</p></div><div className="flex gap-2"><label className="flex items-center gap-2 rounded-lg border border-white/[.07] px-2.5"><Search size={12} className="text-slate-600" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Filter events" className="w-28 bg-transparent py-2 text-[9px] outline-none placeholder:text-slate-700 sm:w-40" /></label><button onClick={() => downloadFile("audit-events.csv", ["id,username,role,action,created_at,details_json", ...filtered.map((event) => [event.id,event.username,event.role,event.action,event.created_at,JSON.stringify(event.details_json)].map((value) => `"${String(value).replaceAll('"','""')}"`).join(","))].join("\n"), "text/csv")} className="secondary-button"><ArrowDownToLine size={12} /> CSV</button></div></div><div className="scrollbar max-h-[440px] overflow-auto"><table className="w-full min-w-[620px] text-left"><thead className="sticky top-0 bg-[#11161C] text-[8px] uppercase tracking-wider text-slate-600"><tr><th className="px-4 py-3">Event</th><th className="px-4 py-3">Actor</th><th className="px-4 py-3">Role</th><th className="px-4 py-3">Timestamp</th></tr></thead><tbody>{filtered.map((event) => <tr key={event.id} className="border-t border-white/[.04] hover:bg-white/[.02]"><td className="px-4 py-3"><span className="mono text-[9px] text-slate-300">{event.action}</span></td><td className="px-4 py-3 text-[9px] text-slate-400">{event.username}</td><td className="px-4 py-3 text-[9px] text-slate-500">{event.role}</td><td className="px-4 py-3 mono text-[8px] text-slate-600">{new Date(event.created_at).toLocaleString()}</td></tr>)}</tbody></table></div></div>
      <div className="space-y-4">
        {user.role === "Admin" && <div className="panel rounded-2xl p-4"><div className="flex items-center justify-between"><div><h2 className="text-sm font-semibold">Guardrail policy</h2><p className="mt-1 text-[9px] text-slate-600">Toggle redaction categories for local inference</p></div><Settings2 size={15} className="text-slate-600" /></div><div className="mt-3 space-y-1.5">{categories.map((category) => <label key={category} className="flex cursor-pointer items-center justify-between rounded-lg px-2 py-2 hover:bg-white/[.025]"><span className="text-[9px] text-slate-400">{category.replaceAll("_", " ")}</span><input type="checkbox" checked={policy[category] ?? true} onChange={(event) => void updatePolicy(category, event.target.checked)} className="accent-[#76B900]" /></label>)}</div></div>}
        {user.role === "Admin" && <div className="panel rounded-2xl p-4"><div className="flex items-center justify-between"><div><h2 className="text-sm font-semibold">Local users</h2><p className="mt-1 text-[9px] text-slate-600">{users.length} accounts · Admin / Auditor / Analyst</p></div><button onClick={() => setShowCreate(true)} className="icon-button"><Plus size={14} /></button></div><div className="mt-3 space-y-2">{users.map((person) => <div key={person.id} className="flex items-center gap-2 rounded-lg border border-white/[.05] bg-white/[.015] px-2.5 py-2"><div className="grid h-7 w-7 place-items-center rounded-full bg-white/[.05] text-[9px] text-slate-400">{person.full_name?.[0] || "U"}</div><div className="min-w-0 flex-1"><div className="truncate text-[9px] text-slate-300">{person.full_name}</div><div className="truncate text-[8px] text-slate-600">{person.email}</div></div><span className="rounded bg-white/[.05] px-1.5 py-1 text-[8px] text-slate-500">{person.role}</span>{person.id !== user.id && <button onClick={() => void removeUser(person.id)} className="text-slate-700 hover:text-rose-300"><Trash2 size={12} /></button>}</div>)}</div></div>}
        {user.role === "Auditor" && <div className="panel rounded-2xl p-4"><div className="flex items-center gap-2 text-xs font-medium"><LockKeyhole size={14} className="text-[#A6E347]" /> Auditor read-only access</div><p className="mt-2 text-[10px] leading-5 text-slate-500">You can verify and export the audit ledger. Guardrail policy and user management are restricted to Administrators.</p></div>}
      </div>
    </div>
    {showCreate && <div className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4"><form onSubmit={createUser} className="panel w-full max-w-md rounded-2xl p-5"><div className="mb-4 flex items-center justify-between"><div><h2 className="text-sm font-semibold">Create local user</h2><p className="mt-1 text-[9px] text-slate-600">Strong password required · 5-attempt lockout</p></div><button type="button" onClick={() => setShowCreate(false)} className="icon-button"><X size={14} /></button></div><div className="space-y-3"><Field label="Full name" value={newUser.full_name} onChange={(value) => setNewUser({ ...newUser, full_name: value })} required /><Field label="Email" value={newUser.email} onChange={(value) => setNewUser({ ...newUser, email: value })} type="email" required /><Field label="Password" value={newUser.password} onChange={(value) => setNewUser({ ...newUser, password: value })} type="password" required /><label className="block text-[10px] text-slate-500">Role<select value={newUser.role} onChange={(event) => setNewUser({ ...newUser, role: event.target.value })} className="mt-1.5 w-full rounded-lg border border-white/[.08] bg-[#090C10] px-3 py-2.5 text-xs text-slate-200"><option>Analyst</option><option>Auditor</option><option>Admin</option></select></label></div><button disabled={loading} className="primary-button mt-5 w-full justify-center">{loading ? "Creating…" : "Create user"}</button></form></div>}
  </div>;
}

export default App;
