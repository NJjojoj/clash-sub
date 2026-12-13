# clash-sub — Clash 订阅自动刷新

自动从多个免费节点源抓取 → mihomo 实测存活 → 外网复验 → 按国家拆分 → 合并成一份可直接导入 Clash Verge 的订阅文件。GitHub Actions 每 3 小时跑一次，产物自动提交。

## 工作流程

1. **抓取**：15 个源（snakem982 / ripaojiedian 在前；2026-12-12 踢出 kooker——实测只剩 1 节点且抓取失败；新增 myfree=my-free-nodes、subspeed=sub-speedtest；barabama / anaer / rad_all 配额 300）
2. **测活**：临时 mihomo 实例并发 24、超时 4s，探测池封顶 1000
3. **复验**：外网目标二次 204 确认真实可达
4. **输出**：`clash-verified.yaml`（精选默认订阅，加密节点按延迟取前 60）+ `clash-full.yaml`（全量，加密+明文）+ `clash-<国家码>.yaml`（按国家拆分）+ `manifest.json`（各源存留率统计）

## 使用

默认订阅 URL（仓库公开，直连即可拉取）——精选版，只含加密节点、按延迟取前 60：

```
https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml
```

全量版（含明文代理节点，勿用于登录/支付）：

```
https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-full.yaml
```

Clash Verge → 订阅 → 粘贴 → 启用即可。AI 服务（ChatGPT / Claude / Gemini / OpenAI API / Cursor / xAI / Devin）分流、国内直连（GEOSITE,cn）与 GitHub/Steam 分流规则由 `refresh.py` 直接生成在产物里，不依赖 Verge override 层。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `refresh.py` | 刷新脚本，本机（Windows，用 Verge 内核）与 Actions（Linux mihomo）双模式 |
| `.github/workflows/refresh.yml` | CI：cron 每 3 小时 + 手动 dispatch |
| `clash-verified.yaml` | 默认订阅：精选加密节点（按延迟取前 60） |
| `clash-full.yaml` | 全量订阅（加密 + 明文节点） |
| `clash-<国家码>.yaml` | 按国家拆分（US/NL/JP/SG/TW…） |
| `manifest.json` | 元数据：更新时间、各源存留、各国节点数 |
| `geoip.metadb` | mihomo 测活用的 GeoIP 数据库 |

## 维护

- 免费节点寿命以小时计，订阅里节点名的延迟是抓取那刻的值，导入后以 Verge 实测为准。
- 本机全量刷新：`python refresh.py`（跑完自动 push）。
- 规则段（AI 分流含 OpenAI API / Cursor / xAI、GEOSITE,cn 国内直连、GitHub/Steam 分流）由 refresh.py 生成在产物里，改规则改 `refresh.py` 的 `rules` 列表。

## 当前状态（2026-12-12 22:15）

- 本机全量刷新产物 71 节点（加密 40 / 明文 31）；15 源入池 2239、探测池封顶 1000、连通 92、复验通过 71。
- 源调整：踢出 kooker（实测仅 1 节点且抓取失败）；新增 myfree=my-free-nodes（86KB/102 节点）、subspeed=sub-speedtest（50KB/26 节点）。
- 实测 chatgpt / claude / gemini 经 AI 分流可达，国内直连不受影响（此前验证口径）。
- 本机另有优化 pipeline（`D:\AI\scripts\clash_pipeline.py`）与 15 天定时优化任务。