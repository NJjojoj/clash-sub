# clash-sub — Clash 订阅自动刷新

自动从多个免费节点源抓取 → mihomo 实测存活 → 外网复验 → 按国家拆分 → 合并成一份可直接导入 Clash Verge 的订阅文件。GitHub Actions 每 3 小时跑一次，产物自动提交。

## 工作流程

1. **抓取**：17 个源（snakem982 / ripaojiedian 在前；2026-12-12 踢出 kooker——实测只剩 1 节点且抓取失败；新增 myfree=my-free-nodes、subspeed=sub-speedtest；2026-12-13 新增 tssfly、autoproxy；barabama / anaer / rad_all 配额 300）
2. **测活**：临时 mihomo 实例并发 24、超时 4s，探测池封顶 1400
3. **复验**：外网目标二次 204 确认真实可达
4. **输出**：单一订阅 `clash-verified.yaml`（全量复验通过节点，加密 + 明文代理）+ `manifest.json`（各源存留/各国节点统计）

## 使用

订阅 URL（仓库公开，直连即可拉取）——单一订阅，全量复验通过节点（加密 + 明文代理）：

```
https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml
```

Clash Verge → 订阅 → 粘贴 → 启用即可。AI 服务（ChatGPT / Claude / Gemini / OpenAI API / Cursor / xAI / Devin）分流、GitHub 走 `🐙 GitHub` 低延迟组、软件内置的 GitHub 国内镜像域名直连（避免被代理拖慢）、国内大模型平台直连、国内直连（GEOSITE,cn）与 Steam 分流规则由 `refresh.py` 直接生成在产物里，不依赖 Verge override 层。

**香港节点保留在节点池与香港池**：AI 服务组默认按台/日/新/美/欧优选出口，香港节点仍保留在全量节点池，可在节点选择或香港池手动切换。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `refresh.py` | 刷新脚本，本机（Windows，用 Verge 内核）与 Actions（Linux mihomo）双模式 |
| `.github/workflows/refresh.yml` | CI：cron 每 3 小时 + 手动 dispatch |
| `clash-verified.yaml` | 唯一订阅：全量复验通过节点（加密 + 明文代理） |
| `manifest.json` | 元数据：更新时间、各源存留、各国节点数 |
| `geoip.metadb` | mihomo 测活用的 GeoIP 数据库 |

## 维护

- 免费节点寿命以小时计，订阅里节点名的延迟是抓取那刻的值，导入后以 Verge 实测为准。
- 本机全量刷新：`python refresh.py`（跑完自动 push）。
- 规则段（AI 分流含 OpenAI API / Cursor / xAI、GEOSITE,cn 国内直连、GitHub/Steam 分流）由 refresh.py 生成在产物里，改规则改 `refresh.py` 的 `rules` 列表。

## 当前状态（2026-12-17）

- 单一订阅 `clash-verified.yaml`：全量复验通过 163 节点（加密 146 / 明文 17），香港节点保留在节点池与香港池。
- 规则：AI/模型 API 置顶走代理；国内大模型平台（DeepSeek/Kimi/智谱/MiniMax/阶跃/百川/讯飞/豆包/火山/通义等）显式 DIRECT 直连；GitHub 镜像域名直连；GEOSITE,cn + GEOIP,CN 兜底国内直连。
- 产物合并：不再生成 `clash-full.yaml` 与 `clash-<国家码>.yaml` 拆分文件，CI 只提交 `clash-verified.yaml` + `manifest.json`。
- 本机另有优化 pipeline（`D:\AI\scripts\clash_pipeline.py`）与 15 天定时优化任务。