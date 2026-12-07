// Sophrosyne 前台可见时长采集（MV3 service worker）
// 定义：attention = 标签页可见 ∩ 窗口有焦点 ∩ 非 idle
// 通过 WebSocket 推送到本地服务；断线自动重连；心跳保活。

const WS_URL = "ws://127.0.0.1:8765/?token=dev-token"; // 部署时改成与 config.ws_token 一致
const RECONNECT_MS = 3000;
const PARTIAL_FLUSH_MS = 60_000; // 长页面每 >=1 分钟增量上报一次

let ws = null;
let connected = false;
let reconnectTimer = null;
let current = null; // { tabId, url, title, startedAt }
let idleState = "active";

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

function send(obj) {
  if (connected && ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify(obj)); } catch (_) {}
  }
}

function connect() {
  try { ws = new WebSocket(WS_URL); } catch (_) { scheduleReconnect(); return; }
  ws.onopen = () => {
    connected = true;
    send({ type: "hello", source: "browser-ext", ext_version: "0.1.0", v: 2 });
    if (current) current.startedAt = now(); // 重连后从此刻续计
  };
  ws.onclose = () => { connected = false; scheduleReconnect(); };
  ws.onerror = () => { try { ws.close(); } catch (_) {} };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => { reconnectTimer = null; connect(); }, RECONNECT_MS);
}

const INTERNAL_PREFIX = ["chrome://", "edge://", "about:", "devtools://", "chrome-extension://"];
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
  if (dur >= 1000) {
    send({
      type: "event",
      source: "browser-ext",
      event_id: `${current.tabId}-${current.startedAt}-${Math.random().toString(36).slice(2, 8)}`,
      ts: new Date(current.startedAt).toISOString(),
      duration_ms: dur,
      duration_kind: "attention",
      subject: { type: "web", name: hostOf(current.url), title: current.title || "" },
      meta: { url: current.url, transition: 0, browser: detectBrowser() },
      profile: "",
    });
  }
  current = null;
}

// 若当前确实处于"可见∩焦点∩非idle"，则开始计时
async function startIfActive() {
  if (idleState !== "active") return;
  const tab = await activeTab();
  if (!tab || !tab.url || isInternal(tab.url)) return;
  const win = await lastFocusedWindow();
  if (!win || !win.focused) return;
  if (current && current.tabId === tab.id && current.url === tab.url) return;
  await finalize();
  current = { tabId: tab.id, url: tab.url, title: tab.title || "", startedAt: now() };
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
if (chrome.idle.setDetectionInterval) chrome.idle.setDetectionInterval(60);

// ── 心跳 + 长页面增量上报 ──
async function flushPartial() {
  if (!current) return;
  const dur = now() - current.startedAt;
  if (dur >= PARTIAL_FLUSH_MS) {
    send({
      type: "event",
      source: "browser-ext",
      event_id: `${current.tabId}-${current.startedAt}-p-${now()}`,
      ts: new Date(current.startedAt).toISOString(),
      duration_ms: dur,
      duration_kind: "attention",
      subject: { type: "web", name: hostOf(current.url), title: current.title || "" },
      meta: { url: current.url, transition: 0, browser: detectBrowser() },
      profile: "",
    });
    current.startedAt = now();
  }
}

chrome.alarms.create("hb", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(async (a) => {
  if (a.name !== "hb") return;
  send({ type: "heartbeat" });
  if (!connected) connect();
  await flushPartial();
});

connect();
startIfActive();
