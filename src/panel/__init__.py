"""前台面板（只读）——承载可交互报告、数据可视化与知识显现。

**对外公开接口**：

| 接口 | 用途 |
|---|---|
| `build_app(cfg, source, *, namer=None, version=...)` | 组装 ASGI 应用（已包安全中间件） |
| `DataSource` / `SubjectNamer` | 面板依赖的端口（Protocol） |
| `ServiceDataSource` / `CachedDataSource` | 端口适配器 / TTL 装饰器 |
| `SecurityMiddleware` / `allowed_hosts` / `SAFE_METHODS` | 安全中间件与 Host 白名单 |
| `PanelCfg`（转出自 `appconfig`） | 面板配置模型——**配置唯一入口在 appconfig** |

**不变量**：只读（不写库）；只经 `DataSource` 取数（不新写 SQL）；不 import `llm`（经 `SubjectNamer` 端口解耦）；
不自行读 config.json（配置由 `appconfig.load_panel_runtime()` 注入）。
"""
from appconfig import PanelCfg

from .app import STATIC_DIR, TEMPLATES_DIR, build_app
from .datasource import CachedDataSource, ServiceDataSource
from .ports import DataSource, SubjectNamer
from .security import SAFE_METHODS, SecurityMiddleware, allowed_hosts

__all__ = [
    "CachedDataSource",
    "DataSource",
    "PanelCfg",
    "SAFE_METHODS",
    "SecurityMiddleware",
    "ServiceDataSource",
    "STATIC_DIR",
    "SubjectNamer",
    "TEMPLATES_DIR",
    "allowed_hosts",
    "build_app",
]
