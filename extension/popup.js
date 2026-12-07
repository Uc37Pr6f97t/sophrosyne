// 弹窗逻辑：开关 / 挡位 / 黑名单增删（与选项页共用 chrome.storage.local）
const DEFAULT_DENY = [
  "mail.google.com", "outlook.com", "mail.qq.com", "alipay.com",
  "taobao.com", "jd.com", "paypal.com", "web.telegram.org",
];
const $ = (id) => document.getElementById(id);

function normHost(s) {
  s = (s || "").trim().toLowerCase();
  if (!s) return "";
  try { if (s.includes("://")) return new URL(s).hostname || ""; } catch (e) {}
  return s.split("/")[0].replace(/^\*\./, "");
}

let deny = [];
const save = (patch) => chrome.storage.local.set(patch, () => {});

function render() {
  const box = $("list");
  box.innerHTML = "";
  if (!deny.length) { box.innerHTML = '<div class="empty">（暂无）</div>'; return; }
  deny.forEach((d, i) => {
    const row = document.createElement("div");
    row.className = "row";
    const span = document.createElement("span");
    span.textContent = d;
    const del = document.createElement("button");
    del.textContent = "删除";
    del.onclick = () => { deny.splice(i, 1); save({ denylist: deny }); render(); };
    row.appendChild(span); row.appendChild(del); box.appendChild(row);
  });
}

function addHost(h) {
  if (h && !deny.includes(h)) { deny.push(h); save({ denylist: deny }); render(); }
}

chrome.storage.local.get(
  { enabled: true, level: 1, denylist: DEFAULT_DENY,
    wsHost: "127.0.0.1", wsPort: 8765, wsToken: "dev-token" },
  (c) => {
    $("enabled").checked = c.enabled !== false;
    $("level").value = String(c.level);
    deny = (c.denylist || []).slice();
    render();
    $("wsHost").value = c.wsHost || "127.0.0.1";
    $("wsPort").value = c.wsPort || 8765;
    $("wsToken").value = c.wsToken || "dev-token";
  }
);

$("saveConn").onclick = () => {
  const host = ($("wsHost").value || "127.0.0.1").trim();
  const port = parseInt($("wsPort").value, 10) || 8765;
  const token = ($("wsToken").value || "").trim();
  save({ wsHost: host, wsPort: port, wsToken: token });
  $("connStatus").textContent = "已保存，正在重连…";
};

$("enabled").onchange = () => save({ enabled: $("enabled").checked });
$("level").onchange = () => save({ level: parseInt($("level").value, 10) });
$("addBtn").onclick = () => { addHost(normHost($("addInput").value)); $("addInput").value = ""; };
$("addCurrent").onclick = () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    addHost(normHost(tabs[0] && tabs[0].url));
  });
};
