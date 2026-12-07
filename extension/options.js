// 选项页逻辑：开关 / 挡位 / 黑名单（与弹窗共用 chrome.storage.local）
const DEFAULT_DENY = [
  "mail.google.com", "outlook.com", "mail.qq.com", "alipay.com",
  "taobao.com", "jd.com", "paypal.com", "web.telegram.org",
];

chrome.storage.local.get({ enabled: true, level: 1, denylist: DEFAULT_DENY }, (cfg) => {
  document.getElementById("enabled").checked = cfg.enabled !== false;
  document.getElementById("level").value = String(cfg.level);
  document.getElementById("denylist").value = (cfg.denylist || []).join("\n");
});

document.getElementById("save").onclick = () => {
  const enabled = document.getElementById("enabled").checked;
  const level = parseInt(document.getElementById("level").value, 10);
  const denylist = document.getElementById("denylist").value
    .split("\n").map((s) => s.trim().toLowerCase()).filter(Boolean);
  chrome.storage.local.set({ enabled, level, denylist }, () => {
    document.getElementById("status").textContent = "已保存（新页面生效）";
  });
};
