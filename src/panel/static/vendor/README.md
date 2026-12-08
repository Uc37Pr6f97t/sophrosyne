# 第三方前端库（本地 vendor，**不用 CDN**——项目承诺全部本地运行）

| 文件 | 库 | 版本 | 来源 | sha256 |
|---|---|---|---|---|
| `echarts.min.js` | Apache ECharts | 5.5.1 | `https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js` | 见下 |
| `htmx.min.js` | htmx.org | 1.9.12 | `https://cdn.jsdelivr.net/npm/htmx.org@1.9.12/dist/htmx.min.js` | 见下 |

```
SHA256 (echarts.min.js) = e84270bd0cd5bdf60fefc26d00c2a391cb2e81f4d26a7a9ee16185a54773a3cf
SHA256 (htmx.min.js)    = 449317ade7881e949510db614991e195c3a099c4c791c24dacec55f9f4a2a452
```

升级方式：重新下载同路径文件 → 覆盖 → 更新本表与 `docs/面板.md`。
**不要**在页面里引用任何远程脚本。
