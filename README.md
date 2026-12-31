# clash-sub · 私人专用 Clash 节点实测订阅

> 定时从多个免费节点源抓取候选 → 用 mihomo 内核实测存活 → 真实外网端点二次复验 → 合并为**单一可直接导入的订阅文件**，由 GitHub Actions 自动提交回仓库。

[![CI](https://github.com/NJjojoj/clash-sub/actions/workflows/refresh.yml/badge.svg)](https://github.com/NJjojoj/clash-sub/actions/workflows/refresh.yml)
[![License](https://img.shields.io/badge/license-personal%20use-lightgrey)](#免责声明)

---

## 目录

- [订阅使用](#订阅使用)
- [工作流程](#工作流程)
- [订阅产物文件](#订阅产物文件)
- [本地维护](#本地维护)
- [相关项目](#相关项目)
- [免责声明](#免责声明)

---

## 订阅使用

订阅 URL（公开仓库，可直连拉取）：

```
https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml
```

导入 Clash Verge / mihomo / FlClash 等客户端即可。产物内置分流规则：AI 服务（ChatGPT / Claude / Gemini / OpenAI API / Cursor / xAI / GitHub 等）走代理，国内大模型平台与国内站点显式直连，不依赖客户端的覆写层。

> 香港节点保留在全量节点池与香港分组中，可在节点选择或香港池手动切换；AI 服务组默认按台 / 日 / 新 / 美 / 欧优选出口。

## 工作流程

1. **抓取**：多源并行拉取候选节点（订阅链接 / 本地 YAML）。
2. **测活**：临时 mihomo 实例并发探测延迟，超时即淘汰。
3. **复验**：对外网目标发 204 / 可达性探测，确认真实可用。
4. **输出**：单一订阅 `clash-verified.yaml`（加密 + 明文代理），配套 `manifest.json` 记录更新时间、各源存留与各国节点数。
5. **手机配置**：`tools/phone.py` 从 `clash-verified.yaml` 按地区筛选候选，实测存活与延迟后按延迟升序取最多 60 个，生成 `phone.yaml`（失败时保留旧版，不影响主流程）。
6. **源体检**：每轮刷新同时落盘 `source-health.json`（各源 HTTP 状态 / 体积 / 耗时 / 解析节点数 / 失败原因），失效源在 `refresh.py` 的 `DISABLED_SOURCES` 中停用留档。

## 订阅产物文件

| 文件 | 作用 |
| --- | --- |
| `clash-verified.yaml` | 唯一订阅：全量复验通过节点（加密 + 明文代理） |
| `manifest.json` | 元数据：更新时间、各源存留、每源存活率与健康度、各国节点数 |
| `source-history.json` | 每源健康度历史：最近若干轮 去重保留 / 复验存活 / 存活率，连续 3 轮 0 存活的源自动降权（配额压缩 + 排到取样最末，重新测出存活即复位） |
| `source-health.json` | 每轮刷新的源抓取体检：各源 HTTP 状态 / 体积 / 耗时 / 解析节点数 / 失败原因，附已停用源名单 |
| `phone.yaml` | 手机专用小配置（mixed-port 7890、fake-ip DNS、国内直连、🚀 手机代理 select + ♻️ 自动选择 url-test），由 `tools/phone.py` 每小时随刷新自动生成 |
| `tools/phone.py` | 手机配置生成脚本：按地区筛候选 → 临时 mihomo 实测延迟 → 最多 60 个按延迟升序写入 `phone.yaml` |
| `geoip.metadb` | mihomo 测活使用的 GeoIP 数据库 |
| `refresh.py` | 刷新脚本：本机（Windows，复用 Verge 内核）与 Actions（Linux 内核）双模式 |
| `.github/workflows/refresh.yml` | CI：定时 cron + 手动 dispatch |

## 本地维护

- **本机全量刷新订阅**：`python refresh.py`（跑完自动 push；需代理访问 GitHub）。
- **刷新脚本双模式**：`python refresh.py`（本机 Windows，复用 Verge 内核）；`python refresh.py --github`（Actions 模式，不自行 push，由 workflow 提交）。
- **改分流规则**：AI 域名规则源在 `refresh.py` 的规则列表。
- **本机单独生成手机配置**：`python tools/phone.py`（失败不改旧 `phone.yaml`；`--limit` 可调节点上限）。
- **单源健康度**：`manifest.json` 的 `source_health` 给出每源本轮 去重保留 / 复验存活 / 存活率 / 连续 0 存活轮数 / 是否已降权；`source-history.json` 保留最近 12 轮明细，跨轮累计。

> 免费节点寿命以小时计，订阅里标注的延迟是抓取那刻的值，导入后以客户端实测为准。

## 相关项目

配套的本机 AI 专用分流代理客户端已独立成仓库：[`NJjojoj/aiproxy`](https://github.com/NJjojoj/aiproxy)（mihomo 内核，只给 AI / 开发者域名走代理，其余直连）。

## 免责声明

本仓库仅供个人学习、研究与自用。免费节点与订阅来源公开，可用性、稳定性与合规性由对应上游提供方负责；使用者应自行遵守所在地区法律法规及相关服务条款。仓库内不包含任何付费节点凭证、账号或密钥。

## 导入前提醒

- 订阅文件为 `clash-verified.yaml`，导入后先在客户端里做一次延迟测速再选节点。
- `manifest.json` 记录本次刷新信息；节点失效属正常现象，等下一次自动刷新或手动触发 Actions 刷新即可。
