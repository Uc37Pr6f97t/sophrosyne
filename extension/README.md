# Sophrosyne 浏览器扩展（注意力采集）

## 作用
采集"前台可见浏览时长"（attention = 标签可见 ∩ 窗口有焦点 ∩ 非 idle），
经 localhost WebSocket 推送到本地服务。

## 安装（开发加载）
1. Chrome/Edge 打开 `chrome://extensions`（Edge: `edge://extensions`）；
2. 开启"开发者模式"；
3. "加载已解压的扩展程序" → 选本目录 `extension/`。

## 配置 token
- `background.js` 顶部 `WS_URL` 的 `token=` 必须与服务端 `config.ws_token` 一致
  （服务端默认 `dev-token`，生产用环境变量 `SOPHROSYNE_WS_TOKEN` 覆盖）。

## 已知限制（MVP）
- MV3 service worker 会被回收，靠 `alarms` 心跳 + 重连维持；
- 只覆盖装了扩展的浏览器；
- attention 片段：切走/关闭/失焦/空闲时结算上报；长页面每 ≥1 分钟增量上报。
