// 选项页逻辑：读写 chrome.storage.local 的 level / denylist
const DEFAULT_DENY = [
  "mail.google.com", "mail.", "outlook.", "bank", "accounts.",
  "paypal", "alipay", "taobao", "jd.com", "wechat", "qq.com",
  "localhost", "127.0.0.1",
];

chrome.storage.local.get({ level: 1, denylist: DEFAULT_DENY }, (cfg) => {
  document.getElementById("level").value = String(cfg.level);
  document.getElementById("denylist").value = (cfg.denylist || []).join("\n");
});

document.getElementById("save").onclick = () => {
  const level = parseInt(document.getElementById("level").value, 10);
  const denylist = document.getElementById("denylist").value
    .split("\n").map((s) => s.trim()).filter(Boolean);
  chrome.storage.local.set({ level, denylist }, () => {
    document.getElementById("status").textContent = "已保存（新页面生效）";
  });
};
