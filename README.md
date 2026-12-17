# clash-sub

> 一个仓库管两件事：**自动刷新并实测可用的 Clash 订阅**，以及基于它的 **AI 专用轻量分流代理客户端 `aiproxy`**。

[![CI](https://github.com/NJjojoj/clash-sub/actions/workflows/refresh.yml/badge.svg)](https://github.com/NJjojoj/clash-sub/actions/workflows/refresh.yml)
[![aiproxy](https://img.shields.io/badge/aiproxy-1.1.11-blue)](https://github.com/NJjojoj/clash-sub/tree/main/aiproxy)
[![License](https://img.shields.io/badge/license- personal%20use-lightgrey)](#免责声明)

---

## 目录

- [一、订阅服务（refresh.py）](#一订阅服务refreshpy)
- [二、aiproxy 客户端](#二aiproxy-客户端)
- [三、仓库结构](#三仓库结构)
- [四、本地维护](#四本地维护)
- [免责声明](#免责声明)

---

## 一、订阅服务（refresh.py）

### 是什么

定时从多个免费节点源抓取候选节点 → 用 mihomo 内核实测存活 → 真实外网端点二次复验 → 合并为**单一可直接导入的订阅文件**，由 GitHub Actions 自动提交回仓库。

### 工作流程

1. **抓取**：多源并行拉取候选节点（订阅链接 / 本地 YAML）。
2. **测活**：临时 mihomo 实例并发探测延迟，超时即淘汰。
3. **复验**：对外网目标发 204 / 可达性探测，确认真实可用。
4. **输出**：单一订阅 `clash-verified.yaml`（加密 + 明文代理），配套 `manifest.json` 记录更新时间、各源存留与各国节点数。

### 直接使用

订阅 URL（公开仓库，可直连拉取）：

```
https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml
```

导入 Clash Verge / mihomo 等客户端即可。产物内置分流规则：AI 服务（ChatGPT / Claude / Gemini / OpenAI API / Cursor / xAI / GitHub 等）走代理，国内大模型平台与国内站点显式直连，不依赖客户端的覆写层。

> **香港节点保留**在全量节点池与香港分组中，可在节点选择或香港池手动切换；AI 服务组默认按台 / 日 / 新 / 美 / 欧优选出口。

### 订阅产物文件

| 文件 | 作用 |
| --- | --- |
| `clash-verified.yaml` | 唯一订阅：全量复验通过节点（加密 + 明文代理） |
| `manifest.json` | 元数据：更新时间、各源存留、各国节点数 |
| `geoip.metadb` | mihomo 测活使用的 GeoIP 数据库 |
| `refresh.py` | 刷新脚本：本机（Windows，复用 Verge 内核）与 Actions（Linux 内核）双模式 |
| `.github/workflows/refresh.yml` | CI：定时 cron + 手动 dispatch |

---

## 二、aiproxy 客户端

### 是什么

`aiproxy` 是一个跑在本机的 **AI 专用轻量分流代理**，基于 mihomo（Clash Meta）内核，单文件 Python 控制器，零第三方依赖。

**只给 AI / 开发者相关域名走代理，其余流量一律直连**；默认只监听 `127.0.0.1`，不写系统代理、不改 DNS、不开 TUN，国内网络不受影响。

### 主要功能

- **双组分流**：`AI` 组（模型 / 编程工具）与外网通用组分别优选、分别固定节点。
- **真实可达性优选**：不只看延迟——先测延迟，再用 Gemini / OpenAI / Anthropic / GitHub 等真实端点复验，最后测吞吐，固定最快且真能用的节点。
- **看门狗自愈**：控制台常驻看门狗按间隔复验当前节点，连续失败自动拉黑并重选；坏节点黑名单带 TTL，临时失败不会被永久拉黑。
- **地区池分组**：按国家 / 地区拆分 url-test 池，Google / Gemini 走独立专组，可单独锁地区池。
- **规则可编辑**：`rules/` 下两张域名表可在控制台编辑、热重载，不换节点不断连接。
- **订阅与自建节点**：支持添加订阅链接 / 本地 YAML，支持粘贴 `ss / vmess / vless / trojan / hysteria2` 分享链接作为自建节点。
- **Web 控制台**：内置浏览器界面（首页 / 代理 / 连接 / 规则 / 订阅 / 日志 / 设置），带离线兜底面板、日志级别筛选、连接排序、流量曲线。
- **程序自更新**：读取 `aiproxy/latest.json` 检查版本并下载更新包覆盖程序文件，自动备份旧版。

### 下载与快速开始

发布件在 [`aiproxy/`](aiproxy/) 目录，保留最近三个版本（当前 **1.1.11**），`latest.json` 指向最新版。

1. 解压发布包到任意目录。
2. 双击 `aiproxy.cmd`（无参 = 控制台 + 内核 + 看门狗），自动拉起内核、优选节点并打开控制台 `http://127.0.0.1:7899/`。
3. 给应用填代理：`127.0.0.1:7898`（HTTP 与 SOCKS5 同端口）。

### 默认端口

| 端口 | 用途 | 绑定 |
| --- | --- | --- |
| `7898` | 混合代理端口（HTTP + SOCKS5） | `127.0.0.1` |
| `7899` | Web 控制台 | `127.0.0.1` |
| `9099` | 内核控制 API（带 secret） | `127.0.0.1` |
| `9100` | 内核 DNS | `127.0.0.1` |

### 源码位置

源码跟踪在 [`aiproxy/src/`](aiproxy/src/)（纯代码；内核、内置运行时、运行态配置、日志与发布包不入库）。面向使用者与二次开发的完整说明见 [`aiproxy/src/README.md`](aiproxy/src/README.md)。

### 适用环境

- Windows 10 / 11，Python 3.9+（发布包已内置运行时；源码运行需自备 Python 3.9+）。
- 内核 `mihomo` v1.19.35，随发布包附带；源码运行可用 `setup` 子命令下载校验。

---

## 三、仓库结构

```
clash-sub/
├─ refresh.py                       订阅刷新脚本（本机 / Actions 双模式）
├─ clash-verified.yaml              单一订阅产物（全量复验通过节点）
├─ manifest.json                    订阅元数据（更新时间 / 存留 / 节点分布）
├─ geoip.metadb                      测活用 GeoIP 库
├─ .github/workflows/refresh.yml    CI 定时刷新工作流
└─ aiproxy/
   ├─ latest.json                   aiproxy 自更新清单（版本 / 包 / 校验和）
   ├─ aiproxy-1.1.9-win-x64.zip     历史发布包（保留最近 3 版）
   ├─ aiproxy-1.1.10-win-x64.zip
   ├─ aiproxy-1.1.11-win-x64.zip
   └─ src/                           aiproxy 纯源码（不含内核 / 运行时 / 运行态）
      ├─ aiproxy.py                  控制器（单文件，零第三方依赖）
      ├─ aiproxy.cmd                 Windows 启动器
      ├─ aiproxy.ico                 程序图标
      ├─ tw_nodes.yaml               本地维护的台湾节点订阅
      ├─ rules/                      分流域名表（主表 + Google 专表）
      ├─ web/                        控制台前端（HTML / CSS / JS / 图标）
      ├─ tools/                      构建与运维辅助脚本
      └─ README.md                   aiproxy 完整使用与开发说明
```

---

## 四、本地维护

- **本机全量刷新订阅**：`python refresh.py`（跑完自动 push；需代理访问 GitHub）。
- **刷新脚本双模式**：`python refresh.py`（本机 Windows，复用 Verge 内核）；`python refresh.py --github`（Actions 模式，不自行 push，由 workflow 提交）。
- **改分流规则**：AI 域名规则源在 `refresh.py` 的规则列表；客户端侧规则在 `aiproxy/src/rules/`。
- **aiproxy 打包发版**：在源码根目录 `python aiproxy.py pack`，生成发布 zip 与 `latest.json` 后上传到 `aiproxy/` 目录。

> 免费节点寿命以小时计，订阅里标注的延迟是抓取那刻的值，导入后以客户端实测为准。

## 免责声明

本仓库仅供个人学习、研究与自用。免费节点与订阅来源公开，可用性、稳定性与合规性由对应上游提供方负责；使用者应自行遵守所在地区法律法规及相关服务条款。仓库内不包含任何付费节点凭证、账号或密钥。
