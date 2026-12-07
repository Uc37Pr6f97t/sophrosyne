# Sophrosyne 浏览器扩展（注意力采集）

## 作用
采集"前台可见浏览时长"（attention = 标签可见 ∩ 窗口有焦点 ∩ 非 idle），
经 localhost WebSocket 推送到本地服务。

## 安装（开发加载）
1. Chrome/Edge 打开 `chrome://extensions`（Edge: `edge://extensions`）；
2. 开启"开发者模式"；
3. "加载已解压的扩展程序" → 选本目录 `extension/`。

## ⚠️ Chrome 137+/158 加载约束（2026-12-07 实测）
- 命令行 `--load-extension` **已被禁用**（158 实测 `ext count:0`，加载被忽略）；
- 编程方式加载未打包扩展，实测可行路径：Chrome 以 `--remote-debugging-port` +
  `--enable-unsafe-extension-debugging` 启动，再调 CDP `Extensions.loadUnpacked`
  （见 `tools/load_ext_unpacked.py`）；
- **日常使用**：在你自己 Chrome/Edge 的 `chrome://extensions` 手动"加载已解压"
  （3 步，重启后仍在），这是最省事的持久方式。

## 配置 token
- `background.js` 顶部 `WS_URL` 的 `token=` 必须与服务端 `config.ws_token` 一致
  （服务端默认 `dev-token`，生产用环境变量 `SOPHROSYNE_WS_TOKEN` 覆盖）。

## 内容采集挡位（多挡位可选）
**点扩展图标**弹出快速面板，可：总开关（启用/停用）、切换挡位、黑名单增删（「＋添加当前网站」一键加入，或手动输入域名）。也可在「扩展选项」页批量编辑。
- **L0**：仅标题/URL/时长（不采内容）
- **L1（默认）**：+ meta 描述 + h1~h3 小标题 + 选中文本（截断）
- **L2**：+ 正文 innerText（≤3000 字）
- **敏感域名黑名单**：命中强制 L0（不采任何内容），邮箱/银行/支付等建议保留。
- 说明：切换对**新打开页面**生效；内容写入事件的 `meta`（description/headings/selection/text），不进表结构。
- 权限提示：内容采集需要 `<all_urls>` 注入权限，安装时浏览器会提示"读取所有网站数据"。

## 已知限制（MVP）
- MV3 service worker 会被回收，靠 `alarms` 心跳 + 重连维持；
- 只覆盖装了扩展的浏览器；
- attention 片段：切走/关闭/失焦/空闲时结算上报；长页面每 ≥1 分钟增量上报。
