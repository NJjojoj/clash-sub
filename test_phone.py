# -*- coding: utf-8 -*-
"""phone.py 离线单测：不联网、不起内核，只测地区筛选与输出模板结构。
运行：python test_phone.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
import phone  # noqa: E402

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("  ✅ " if cond else "  ❌ ") + name)


proxies = [
    {"name": "🇺🇸 US LosAngeles 12ms #01", "type": "ss", "server": "1.1.1.1", "port": 443},
    {"name": "🇭🇰 HK 保送 323", "type": "http", "server": "2.2.2.2", "port": 8999},
    {"name": "🇩🇪 DE Frankfurt 193ms #678", "type": "vless", "server": "3.3.3.3", "port": 443},
    {"name": "🇳🇱 NL 保送 01", "type": "ss", "server": "4.4.4.4", "port": 443},
    {"name": "🇸🇬 SG 保送 23", "type": "ss", "server": "5.5.5.5", "port": 443},
    {"name": "🇫🇷 FR 保送 03", "type": "ss", "server": "6.6.6.6", "port": 443},
    {"name": "🇬🇧 GB 保送 02", "type": "ss", "server": "7.7.7.7", "port": 443},
    {"name": "🇨🇦 CA Montreal 54ms #614", "type": "ss", "server": "8.8.8.8", "port": 443},
    {"name": "新西兰 001", "type": "ss", "server": "9.9.9.9", "port": 443},
    {"name": "🇷🇺 RU Moscow 01", "type": "ss", "server": "10.0.0.1", "port": 443},
    {"name": "未知节点 01", "type": "ss", "server": "10.0.0.2", "port": 443},
]
cands = phone.pick_candidates(proxies)
names = [p["name"] for p in cands]
check("按地区筛出 9 个目标地区节点，排除 RU/未知",
      len(cands) == 9 and not any("RU" in n or "未知" in n for n in names))
check("US/HK/DE/NL/SG/FR/GB/CA/NZ 都覆盖",
      all(any(k in n for n in names) for k in ("US", "HK", "DE", "NL", "SG", "FR", "GB", "CA", "新西兰")))

doc = phone.build_doc(cands)
check("模板端口与局域网设置", doc["mixed-port"] == 7890 and doc["allow-lan"] is False)
check("fake-ip DNS 与 223.5.5.5",
      doc["dns"]["enhanced-mode"] == "fake-ip" and "223.5.5.5" in doc["dns"]["default-nameserver"])
check("cn 直连规则与兜底手机代理",
      "GEOSITE,cn,DIRECT" in doc["rules"] and "GEOIP,cn,DIRECT,no-resolve" in doc["rules"]
      and doc["rules"][-1] == "MATCH,🚀 手机代理")
groups = {g["name"]: g for g in doc["proxy-groups"]}
check("select 组含自动选择且排在首位",
      groups["🚀 手机代理"]["type"] == "select"
      and groups["🚀 手机代理"]["proxies"][0] == "♻️ 自动选择")
check("select 组末尾保留全部节点可手动选",
      groups["🚀 手机代理"]["proxies"][-len(names):] == names)
check("自动选择 url-test 含全部节点",
      groups["♻️ 自动选择"]["type"] == "url-test"
      and groups["♻️ 自动选择"]["proxies"] == names)
# 2026-12-31 手机规则升级：AI 优选组 / 地区组 / AI 与 Telegram 规则
ai = groups.get("🤖 AI 优选")
check("AI 优选组存在且只含非封锁地区节点",
      ai is not None and ai["type"] == "url-test"
      and any("US" in n for n in ai["proxies"]) and any("SG" in n for n in ai["proxies"])
      and not any("HK" in n or "RU" in n for n in ai["proxies"]))
check("AI 优选组排在 select 组里",
      "🤖 AI 优选" in groups["🚀 手机代理"]["proxies"])
check("地区分组存在（美国/香港/德国等）",
      all(any(k in g for g in groups) for k in ("美国", "香港", "德国", "新加坡")))
rules = doc["rules"]
check("AI 域名走 AI 优选（chatgpt/claude/gemini）",
      "DOMAIN-SUFFIX,chatgpt.com,🤖 AI 优选" in rules
      and "DOMAIN-SUFFIX,claude.ai,🤖 AI 优选" in rules
      and "DOMAIN-SUFFIX,gemini.google.com,🤖 AI 优选" in rules)
check("AI 规则排在 cn 直连之前",
      rules.index("DOMAIN-SUFFIX,chatgpt.com,🤖 AI 优选") < rules.index("GEOSITE,cn,DIRECT"))
check("Telegram 裸 IP 和域名走美国组",
      any(r.startswith("IP-CIDR,149.154.160.0/20,🇺🇸 美国") for r in rules)
      and "DOMAIN-SUFFIX,telegram.org,🇺🇸 美国" in rules
      and "DOMAIN-SUFFIX,t.me,🇺🇸 美国" in rules)
check(".cn 直连",
      "DOMAIN-SUFFIX,cn,DIRECT" in rules)

# 2026-12-31 HK 兜底：海外 runner 测不到 HK，用本机实测清单补名额
base = [dict(p) for p in cands if "US" in p["name"] or "SG" in p["name"] or "DE" in p["name"]]
extra = [{"name": "🇭🇰 HK 保送 313", "type": "ss", "server": "9.9.9.9", "port": 443},
         {"name": "🇭🇰 HK 保送 314", "type": "ss", "server": "9.9.9.8", "port": 443},
         {"name": "🇺🇸 US 不该补", "type": "ss", "server": "9.9.9.7", "port": 443}]
merged = [dict(p) for p in base]
added = phone.merge_hk_extra(merged, extra, limit=len(base), hk_quota=2)
check("HK 兜底补到名额且只补 HK、总数不超限",
      added == 2 and sum(1 for p in merged if "HK" in p["name"]) == 2
      and len(merged) == len(base) and not any("不该补" in p["name"] for p in merged))
merged2 = [dict(p) for p in base] + [{"name": "🇭🇰 HK 已有", "type": "ss", "server": "8.8.8.8", "port": 443}]
added2 = phone.merge_hk_extra(merged2, extra, limit=len(base) + 1, hk_quota=2)
check("已有 HK 时只补差额", added2 == 1 and sum(1 for p in merged2 if "HK" in p["name"]) == 2)

n_bad = sum(1 for _, ok in PASS if not ok)
print(f"\n{len(PASS) - n_bad}/{len(PASS)} OK")
sys.exit(1 if n_bad else 0)
