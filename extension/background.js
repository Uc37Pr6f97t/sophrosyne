// Sophrosyne 前台可见时长采集（MV3 service worker）
// 定义：attention = 标签页可见 ∩ 窗口有焦点 ∩ 非 idle
// 通过 WebSocket 推送到本地服务；断线自动重连；心跳保活。

const RECONNECT_MS = 3000;
// 连接配置（弹窗填写，存 storage；默认值兜底）
let conn = { host: "127.0.0.1", port: 8765, token: "dev-token" };
// 运营策略/上限（连上后由 hello ack 的 ext_config 下发覆盖；不含用户偏好）
let policy = { min_segment_ms: 1000, partial_flush_ms: 60000, heartbeat_min: 0.5,
  idle_s: 60, max_desc: 400, max_headings: 10, max_text: 3000, max_sel: 400 };

chrome.storage.local.get({ wsHost: "127.0.0.1", wsPort: 8765, wsToken: "dev-token" }, (c) => {
  conn.host = c.wsHost; conn.port = c.wsPort; conn.token = c.wsToken;
  connect();
});
chrome.storage.onChanged.addListener((ch) => {
  if (ch.wsHost || ch.wsPort || ch.wsToken) {
    chrome.storage.local.get({ wsHost: "127.0.0.1", wsPort: 8765, wsToken: "dev-token" }, (c) => {
      conn.host = c.wsHost; conn.port = c.wsPort; conn.token = c.wsToken;
      try { if (ws) ws.close(); } catch (_) {}
    });
  }
});
function applyPolicy(p) {
  if (!p) return;
  Object.assign(policy, p);
  if (chrome.idle.setDetectionInterval && p.idle_s) chrome.idle.setDetectionInterval(p.idle_s);
  if (p.heartbeat_min) { try { chrome.alarms.create("hb", { periodInMinutes: p.heartbeat_min }); } catch (_) {} }
}

let ws = null;
let connected = false;
let reconnectTimer = null;
let current = null; // { tabId, url, title, startedAt }
let idleState = "active";

// ── 内容采集（多挡位）：页面加载完成时 scripting 抽取，按 URL 缓存 ──
const pageCache = {}; // url -> data
let cfg = { enabled: true, level: 1, denylist: [] };
chrome.storage.local.get({ enabled: true, level: 1, denylist: [] }, (c) => {
  cfg.enabled = c.enabled !== false;
  cfg.level = c.level;
  cfg.denylist = c.denylist || [];
});
chrome.storage.onChanged.addListener((ch) => {
  if (ch.enabled) {
    cfg.enabled = ch.enabled.newValue !== false;
    if (!cfg.enabled) finalize(); // 关闭时立即结算当前段
  }
  if (ch.level) cfg.level = ch.level.newValue;
  if (ch.denylist) cfg.denylist = ch.denylist.newValue;
});

function hostOfStr(u) { try { return new URL(u).hostname || ""; } catch (_) { return ""; } }
// 域名黑名单：命中自身或其子域（example.com 命中 www.example.com）
function isDenied(host) {
  return (cfg.denylist || []).some((d) => d && (host === d || host.endsWith("." + d)));
}

async function extractInTab(tabId, url) {
  if (!cfg.enabled || cfg.level <= 0) return;
  if (isDenied(hostOfStr(url))) return;
  try {
    const [res] = await chrome.scripting.executeScript({
      target: { tabId },
      args: [cfg.level, policy],
      func: (level, pol) => {
        const out = {};
        const md = document.querySelector('meta[name="description"]');
        if (md && md.content) out.description = md.content.slice(0, pol.max_desc);
        const heads = Array.from(document.querySelectorAll("h1,h2,h3"))
          .map((e) => (e.innerText || "").trim()).filter(Boolean)
          .slice(0, pol.max_headings).map((s) => s.slice(0, 100));
        if (heads.length) out.headings = heads;
        const sel = (window.getSelection && window.getSelection().toString().trim()) || "";
        if (sel) out.selection = sel.slice(0, pol.max_sel);
        if (level >= 2 && document.body) out.text = (document.body.innerText || "").slice(0, pol.max_text);
        return out;
      },
    });
    if (res && res.result) {
      pageCache[url] = res.result; // 按 URL 缓存，规避标签切换时序
      const keys = Object.keys(pageCache);
      if (keys.length > 300) delete pageCache[keys[0]];
    }
  } catch (e) { /* 受限页面注入失败，忽略 */ }
}

chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  if (info.status === "complete" && tab && tab.url) extractInTab(tabId, tab.url);
});
// 主要触发：webNavigation 事件可靠（attention 段即靠它），页面加载完成时抽取内容
chrome.webNavigation.onCompleted.addListener((d) => {
  if (d.frameId === 0 && d.url) extractInTab(d.tabId, d.url);
});

const now = () => Date.now();

function detectBrowser() {
  const ua = navigator.userAgent;
  if (ua.includes("Edg/")) return "edge";
  if (ua.includes("Chrome/")) return "chrome";
  return "unknown";
}

function hostOf(u) {
  try { return new URL(u).hostname || ""; } catch (_) { return ""; }
}

// 结算事件时构造 meta：基础字段 + 命中的页面内容（按 URL 查缓存）
function buildMeta(forUrl) {
  const base = { url: forUrl, transition: 0, browser: detectBrowser() };
  const c = pageCache[forUrl];
  if (c) Object.assign(base, c);
  return base;
}

function send(obj) {
  if (connected && ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify(obj)); } catch (_) {}
  }
}

function connect() {
  const url = `ws://${conn.host}:${conn.port}/?token=${encodeURIComponent(conn.token)}`;
  try { ws = new WebSocket(url); } catch (_) { scheduleReconnect(); return; }
  ws.onopen = () => {
    connected = true;
    send({ type: "hello", source: "browser-ext", ext_version: "0.2.0", v: 2 });
    if (current) current.startedAt = now(); // 重连后从此刻续计
  };
  ws.onmessage = (ev) => {
    try { const m = JSON.parse(ev.data); if (m && m.ext_config) applyPolicy(m.ext_config); } catch (_) {}
  };
  ws.onclose = () => { connected = false; scheduleReconnect(); };
  ws.onerror = () => { try { ws.close(); } catch (_) {} };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => { reconnectTimer = null; connect(); }, RECONNECT_MS);
}

const INTERNAL_PREFIX = ["chrome://", "edge://", "about:", "devtools://",
  "chrome-extension://", "extension://", "file://", "view-source:",
  "chrome-search://", "edge-search://"];
const isInternal = (u) => INTERNAL_PREFIX.some((p) => u.startsWith(p));

function activeTab() {
  return new Promise((res) =>
    chrome.tabs.query({ active: true, lastFocusedWindow: true }, (t) => res(t[0] || null))
  );
}
function lastFocusedWindow() {
  return new Promise((res) => chrome.windows.getLastFocused((w) => res(w || null)));
}

// 结束当前片段并按累计时长上报
async function finalize() {
  if (!current) return;
  const dur = now() - current.startedAt;
  if (dur >= policy.min_segment_ms) {
    send({
      type: "event",
      source: "browser-ext",
      event_id: `${current.tabId}-${current.startedAt}-${Math.random().toString(36).slice(2, 8)}`,
      ts: new Date(current.startedAt).toISOString(),
      duration_ms: dur,
      duration_kind: "attention",
      subject: { type: "web", name: hostOf(current.url), title: current.title || "" },
      meta: buildMeta(current.url),
      profile: "",
    });
  }
  current = null;
}

// 若当前确实处于"可见∩焦点∩非idle"，则开始计时
async function startIfActive() {
  if (!cfg.enabled) return;
  if (idleState !== "active") return;
  const tab = await activeTab();
  if (!tab || !tab.url || isInternal(tab.url)) return;
  const win = await lastFocusedWindow();
  if (!win || !win.focused) return;
  if (current && current.tabId === tab.id && current.url === tab.url) return;
  await finalize();
  current = { tabId: tab.id, url: tab.url, title: tab.title || "", startedAt: now() };
  extractInTab(tab.id, tab.url); // 段开始时也抽一次（webNavigation 路径的兜底）
}

async function onTransition() { await finalize(); await startIfActive(); }

// ── 状态变更监听 ──
chrome.tabs.onActivated.addListener(() => onTransition());
chrome.tabs.onRemoved.addListener(async (tabId) => {
  if (current && current.tabId === tabId) await finalize();
});
chrome.windows.onFocusChanged.addListener(async (wid) => {
  if (wid === chrome.windows.WINDOW_ID_NONE) await finalize();
  else await onTransition();
});
chrome.webNavigation.onCommitted.addListener(async (d) => {
  if (d.frameId === 0) await onTransition();
});
chrome.tabs.onUpdated.addListener(async (tabId, info) => {
  if (info.url && current && current.tabId === tabId) await onTransition();
});
chrome.idle.onStateChanged.addListener(async (s) => {
  idleState = s;
  if (s !== "active") await finalize();
  else await startIfActive();
});
if (chrome.idle.setDetectionInterval) chrome.idle.setDetectionInterval(policy.idle_s);

// ── 心跳 + 长页面增量上报 ──
async function flushPartial() {
  if (!current) return;
  const dur = now() - current.startedAt;
  if (dur >= policy.partial_flush_ms) {
    send({
      type: "event",
      source: "browser-ext",
      event_id: `${current.tabId}-${current.startedAt}-p-${now()}`,
      ts: new Date(current.startedAt).toISOString(),
      duration_ms: dur,
      duration_kind: "attention",
      subject: { type: "web", name: hostOf(current.url), title: current.title || "" },
      meta: buildMeta(current.url),
      profile: "",
    });
    current.startedAt = now();
  }
}

chrome.alarms.create("hb", { periodInMinutes: policy.heartbeat_min });
chrome.alarms.onAlarm.addListener(async (a) => {
  if (a.name !== "hb") return;
  send({ type: "heartbeat" });
  if (!connected) connect();
  await flushPartial();
});

startIfActive();
