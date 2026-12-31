# -*- coding: utf-8 -*-
"""从 clash-verified.yaml 按地区筛候选，起临时 mihomo 实测存活与延迟，
按延迟升序取最多 60 个生成手机配置 phone.yaml。

用法：python tools/phone.py
环境变量：MIHOMO_BIN 可指定 mihomo 路径；默认找仓库 bin/mihomo、本机 aiproxy / Verge 内核。
失败（0 存活 / 校验不过）时直接退出且不覆盖旧 phone.yaml，由调用方忽略退出码即可保留旧版。
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TEST_URL = "https://www.gstatic.com/generate_204"
HEADER = (
    "# 手机专用配置（国内实测存活节点，按延迟升序，最多 60 个）\n"
    "# 分流：私网直连 → AI 服务走 🤖 AI 优选（US/JP/SG/TW/KR/GB…，避开香港）→ Telegram 裸 IP 走代理\n"
    "#       → 国内直连（GEOSITE/GEOIP cn）→ 其余走 🚀 手机代理（默认 ♻️ 自动选择，可手动切地区/节点）\n"
)

REGION_PATS = (
    ("US", r"🇺🇸|美国|美國|united states|\bUSA?\b|洛杉矶|圣何塞|纽约|西雅图|达拉斯|芝加哥|迈阿密|"
           r"硅谷|凤凰城|亚特兰大|波特兰|拉斯维加斯|华盛顿|休斯顿|丹佛|波士顿|弗吉尼亚|俄亥俄|"
           r"俄勒冈|加州|得州|德州|los angeles|san jose|new york|seattle|dallas|chicago|miami|"
           r"silicon valley|phoenix|atlanta|portland|las vegas|washington|houston|denver|boston|"
           r"virginia|ohio|oregon|california|texas"),
    ("HK", r"🇭🇰|香港|Hong\s*Kong|\bHK\b"),
    ("TW", r"🇹🇼|台湾|台灣|Taiwan|Taipei|\bTW\b"),
    ("JP", r"🇯🇵|日本|Japan|\bJP\b"),
    ("SG", r"🇸🇬|新加坡|Singapore|\bSG\b"),
    ("KR", r"🇰🇷|韩国|韓國|Korea|\bKR\b"),
    ("DE", r"🇩🇪|德国|德國|Germany|\bDE\b"),
    ("GB", r"🇬🇧|英国|英國|United Kingdom|\bGB\b|\bUK\b"),
    ("NL", r"🇳🇱|荷兰|荷蘭|Netherlands|\bNL\b"),
    ("FR", r"🇫🇷|法国|法國|France|\bFR\b"),
    ("CA", r"🇨🇦|加拿大|Canada|\bCA\b"),
    ("NZ", r"🇳🇿|新西兰|紐西蘭|New\s*Zealand|\bNZ\b"),
    ("AU", r"🇦🇺|澳大利亚|澳洲|Australia|\bAU\b"),
    ("IN", r"🇮🇳|印度|India|\bIN\b"),
)
REGION_RES = [(code, re.compile(pat, re.I)) for code, pat in REGION_PATS]

DNS_BLOCK = {
    "enable": True,
    "ipv6": False,
    "enhanced-mode": "fake-ip",
    "fake-ip-range": "198.18.0.1/16",
    "fake-ip-filter": [
        "*.lan", "*.local", "localhost.ptlogin2.qq.com", "+.msftconnecttest.com",
        "+.msftncsi.com", "time.*.com", "ntp.*.com", "*.ntp.org.cn",
        "+.stun.*.*", "+.stun.*.*.*", "*.market.xiaomi.com", "*.wifi.com",
    ],
    "default-nameserver": ["223.5.5.5", "119.29.29.29"],
    "nameserver": ["https://dns.alidns.com/dns-query", "https://doh.pub/dns-query"],
    "proxy-server-nameserver": ["https://dns.alidns.com/dns-query", "https://doh.pub/dns-query"],
    "respect-rules": True,
}
RULES = [
    "GEOSITE,private,DIRECT",
    "GEOIP,private,DIRECT,no-resolve",
    "GEOSITE,cn,DIRECT",
    "GEOIP,cn,DIRECT,no-resolve",
    "MATCH,🚀 手机代理",
]

# ---- 2026-12-31 手机规则升级（Master：手机也要做，规则自己思考）----
# AI 服务单独走「🤖 AI 优选」组（只挑 ChatGPT/Gemini 不封地区的节点：US/JP/SG/TW/KR/GB/DE…，
# 排除 HK —— OpenAI/Claude 对香港是地区封锁，走 HK 反而打不开），其余外网走「🚀 手机代理」。
GROUP_PHONE = "🚀 手机代理"
GROUP_AUTO = "♻️ 自动选择"
GROUP_AI = "🤖 AI 优选"
# AI 优选候选地区（按优先顺序展示，url-test 只按延迟选）
AI_OK_REGIONS = ("US", "JP", "SG", "TW", "KR", "GB", "DE", "NL", "FR", "CA", "AU", "NZ")
# 地区分组名（手机端手动切换用）
REGION_GROUPS = (
    ("US", "🇺🇸 美国"), ("HK", "🇭🇰 香港"), ("TW", "🇹🇼 台湾"), ("JP", "🇯🇵 日本"),
    ("SG", "🇸🇬 新加坡"), ("KR", "🇰🇷 韩国"), ("DE", "🇩🇪 德国"), ("GB", "🇬🇧 英国"),
    ("NL", "🇳🇱 荷兰"), ("FR", "🇫🇷 法国"), ("CA", "🇨🇦 加拿大"), ("NZ", "🇳🇿 新西兰"),
    ("AU", "🇦🇺 澳大利亚"), ("IN", "🇮🇳 印度"),
)
# AI 域名（对齐 aiproxy 的 AI 分流域名核心清单；手机端不锁 US，但要避开被封锁地区）
AI_DOMAINS = (
    # OpenAI / ChatGPT
    "openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com", "sora.com",
    # Anthropic / Claude
    "anthropic.com", "claude.ai", "claudeusercontent.com",
    # Google / Gemini
    "gemini.google.com", "aistudio.google.com", "generativelanguage.googleapis.com",
    "generativeai.google", "aiplatform.googleapis.com", "ai.google.dev", "makersuite.google.com",
    "bard.google.com", "deepmind.com", "deepmind.google", "google.ai",
    "notebooklm.google", "notebooklm-pa.googleapis.com", "cloudcode-pa.googleapis.com",
    "alkalimakersuite-pa.googleapis.com", "alkalimakersuite-pa.sandbox.google.com",
    "geller-pa.googleapis.com", "proactivebackend-pa.googleapis.com",
    "geminiweb-pa.clients6.google.com", "geminiweb-pa.clients.google.com",
    # Google 登录/静态（Gemini 网页整站同出口）
    "accounts.google.com", "apis.google.com", "clients6.google.com", "clients.google.com",
    "gstatic.com", "googleusercontent.com", "googleapis.com", "ggpht.com", "gvt1.com",
    "recaptcha.net", "accounts.youtube.com", "g.co",
    # xAI / Grok / X
    "x.ai", "grok.com",
    # Perplexity / Mistral / Meta AI / 其他
    "perplexity.ai", "mistral.ai", "poe.com", "copilot.microsoft.com", "copilot.github.com",
    "openrouter.ai", "huggingface.co", "meta.ai", "cursor.com", "cursor.sh", "windsurf.com",
    "codeium.com", "v0.dev", "vercel.ai",
)
# Telegram 官方 IP 段（与 aiproxy 同源：core.telegram.org/resources/cidr.txt）
TELEGRAM_CIDRS = (
    "91.108.56.0/22", "91.108.4.0/22", "91.108.8.0/22", "91.108.16.0/22", "91.108.12.0/22",
    "149.154.160.0/20", "91.105.192.0/23", "91.108.20.0/22", "185.76.151.0/24",
)


GROUP_US = "🇺🇸 美国"
# Telegram 域名（走美国组；Master 2027-01-01：「手机的节点 tele 你帮我改美国的」）
TELEGRAM_DOMAINS = ("telegram.org", "t.me", "telegram.me", "telegra.ph", "telesco.pe", "tdesktop.com")


def build_rules(ai_group=GROUP_AI, tele_group=None):
    """手机端规则：私网直连 → AI 服务走 AI 优选 → Telegram（域名+裸 IP）走美国组（没有美国节点时退回手机代理）
    → 国内直连 → 兜底走手机代理。"""
    tele_group = tele_group or GROUP_PHONE
    rules = [
        "GEOSITE,private,DIRECT",
        "GEOIP,private,DIRECT,no-resolve",
    ]
    for d in AI_DOMAINS:
        rules.append("DOMAIN-SUFFIX,%s,%s" % (d, ai_group))
    for d in TELEGRAM_DOMAINS:
        rules.append("DOMAIN-SUFFIX,%s,%s" % (d, tele_group))
    for cidr in TELEGRAM_CIDRS:
        rules.append("IP-CIDR,%s,%s,no-resolve" % (cidr, tele_group))
    rules += [
        "GEOSITE,cn,DIRECT",
        "DOMAIN-SUFFIX,cn,DIRECT",
        "GEOIP,cn,DIRECT,no-resolve",
        "MATCH,%s" % GROUP_PHONE,
    ]
    return rules


def find_mihomo():
    cands = [os.environ.get("MIHOMO_BIN"), os.path.join(REPO, "bin", "mihomo"),
             r"D:\Apps\aiproxy\bin\mihomo.exe",
             r"C:\Program Files\Clash Verge\verge-mihomo.exe"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def pick_candidates(proxies):
    picked = []
    for p in proxies:
        name = str(p.get("name", ""))
        for _code, rx in REGION_RES:
            if rx.search(name):
                picked.append(p)
                break
    return picked


def region_of(name):
    for code, rx in REGION_RES:
        if rx.search(str(name)):
            return code
    return ""


def merge_hk_extra(chosen, extras, limit, hk_quota):
    """把 HK 兜底节点补进 chosen，直到 HK 数量达到 hk_quota（总数不超过 limit，从末尾非 HK 节点腾位置）。
    返回实际补入的个数。"""
    hk_have = sum(1 for p in chosen if region_of(p["name"]) == "HK")
    seen = {p["name"] for p in chosen}
    added = 0
    for p in extras:
        if not isinstance(p, dict) or not p.get("name") or not p.get("server") or not p.get("type"):
            continue
        if region_of(p["name"]) != "HK" or p["name"] in seen:
            continue
        if hk_have + added >= hk_quota:
            break
        if len(chosen) >= limit:
            drop = next((i for i in range(len(chosen) - 1, -1, -1)
                         if region_of(chosen[i]["name"]) != "HK"), None)
            if drop is None:
                break
            chosen.pop(drop)
        seen.add(p["name"])
        chosen.append(dict(p))
        added += 1
    return added


def build_doc(proxies):
    names = [p["name"] for p in proxies]
    by_region = {}
    for p in proxies:
        code = region_of(p["name"])
        if code:
            by_region.setdefault(code, []).append(p["name"])
    # 地区分组：只对真有节点的地区建组，顺序按 REGION_GROUPS
    region_groups = []
    region_names = []
    for code, label in REGION_GROUPS:
        ns = by_region.get(code) or []
        if not ns:
            continue
        region_groups.append({"name": label, "type": "url-test", "url": TEST_URL, "interval": 120,
                              "tolerance": 50, "lazy": True, "proxies": ns})
        region_names.append(label)
    # AI 优选：只含不被 OpenAI/Claude 地区封锁的地区节点
    ai_names = [n for code in AI_OK_REGIONS for n in (by_region.get(code) or [])]
    groups = [
        {"name": GROUP_PHONE, "type": "select",
         "proxies": [GROUP_AUTO] + ([GROUP_AI] if ai_names else []) + region_names + names},
        {"name": GROUP_AUTO, "type": "url-test", "url": TEST_URL, "interval": 120,
         "tolerance": 50, "lazy": True, "proxies": names},
    ]
    if ai_names:
        groups.append({"name": GROUP_AI, "type": "url-test", "url": TEST_URL, "interval": 120,
                       "tolerance": 80, "lazy": True, "proxies": ai_names})
    groups += region_groups
    return {
        "mixed-port": 7890,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "warning",
        "ipv6": False,
        "unified-delay": True,
        "tcp-concurrent": True,
        "keep-alive-interval": 30,
        "dns": DNS_BLOCK,
        "proxies": proxies,
        "proxy-groups": groups,
        "rules": build_rules(tele_group=GROUP_US if by_region.get("US") else GROUP_PHONE),
    }


def geo_data_dir():
    """mihomo -t 需要 GeoSite/GeoIP 数据库；本机从已有目录拷贝到临时目录，
    Actions 上仓库自带 geoip.metadb 且可联网下载 GeoSite，直接用仓库根目录。"""
    dirs = [os.path.join(os.path.expanduser("~"), ".config", "mihomo"),
            os.path.join(os.environ.get("APPDATA", ""),
                         "io.github.clash-verge-rev.clash-verge-rev"),
            "D:/Apps/aiproxy/run", REPO]
    src_gs = src_gi = None
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for gs in ("GeoSite.dat", "geosite.dat"):
            p = os.path.join(d, gs)
            if os.path.isfile(p) and os.path.getsize(p) > 1000000:
                src_gs = p
                break
        for gi in ("geoip.metadb", "Country.mmdb"):
            p = os.path.join(d, gi)
            if os.path.isfile(p) and os.path.getsize(p) > 1000000:
                src_gi = p
                break
        if src_gs and src_gi:
            break
    if not (src_gs and src_gi):
        return REPO
    out = os.path.join(REPO, "_work", "phone_geo")
    os.makedirs(out, exist_ok=True)
    for src, name in ((src_gs, "GeoSite.dat"), (src_gi, "geoip.metadb")):
        dst = os.path.join(out, name)
        if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
            shutil.copyfile(src, dst)
    return out


def validate(mihomo, cfg_path):
    data_dir = geo_data_dir()
    r = subprocess.run([mihomo, "-t", "-d", data_dir, "-f", cfg_path],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    if r.returncode != 0:
        return False, (r.stderr or r.stdout or "")[-800:]
    try:
        data = yaml.safe_load(open(cfg_path, encoding="utf-8"))
    except Exception as e:
        return False, f"yaml parse: {e}"
    for key in ("proxies", "proxy-groups", "rules"):
        if not data.get(key):
            return False, f"missing key: {key}"
    names = [p["name"] for p in data["proxies"]]
    if len(names) != len(set(names)):
        return False, "duplicate proxy names"
    groups = {g["name"]: g for g in data["proxy-groups"]}
    for gname in (GROUP_PHONE, GROUP_AUTO):
        g = groups.get(gname)
        if not g:
            return False, f"missing group: {gname}"
        if set(names) - set(g.get("proxies", [])):
            return False, f"group {gname} missing proxies"
    if GROUP_AUTO not in groups[GROUP_PHONE]["proxies"]:
        return False, "🚀 手机代理 missing ♻️ 自动选择"
    # 所有组里引用的名字都必须存在（节点名或已定义的组名）
    known = set(names) | set(groups)
    for gname, g in groups.items():
        for p in g.get("proxies", []):
            if p not in known:
                return False, f"group {gname} references unknown proxy: {p}"
    # 规则引用的组必须存在（AI 域名、Telegram 域名与 IP 段）
    for r in data["rules"]:
        parts = r.split(",")
        if parts[0] == "DOMAIN-SUFFIX" and (parts[1] in AI_DOMAINS or parts[1] in TELEGRAM_DOMAINS) and parts[2] not in groups:
            return False, f"rule references missing group: {parts[2]}"
        if parts[0] in ("IP-CIDR", "IP-CIDR6") and parts[2] not in groups:
            return False, f"rule references missing group: {parts[2]}"
    return True, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.path.join(REPO, "clash-verified.yaml"))
    ap.add_argument("--output", default=os.path.join(REPO, "phone.yaml"))
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--min", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=5000)
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--hk-extra", default=os.path.join(REPO, "phone-hk-extra.yaml"),
                    help="本机实测的 HK 兜底节点清单（yaml 列表），海外 runner 测不到 HK 时用来补名额")
    ap.add_argument("--hk-quota", type=int, default=20, help="phone.yaml 里至少保留的 HK 节点数（0=不留兜底）")
    args = ap.parse_args()

    mihomo = find_mihomo()
    if not mihomo:
        print("❌ 找不到 mihomo 内核（可设 MIHOMO_BIN）")
        return 1
    if not os.path.isfile(args.input):
        print(f"❌ 输入不存在：{args.input}")
        return 1
    try:
        src = yaml.safe_load(open(args.input, encoding="utf-8"))
    except Exception as e:
        print(f"❌ 读取订阅失败：{e}")
        return 1
    all_proxies = [p for p in (src.get("proxies") or [])
                   if isinstance(p, dict) and p.get("name") and p.get("type") and p.get("server")]
    cands = pick_candidates(all_proxies)
    print(f"候选节点 {len(cands)}/{len(all_proxies)}（按地区标记筛选）")
    if not cands:
        print("❌ 没有匹配地区的候选节点")
        return 1

    work = os.path.join(REPO, "_work", "phone")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    api_port, mixed_port = free_port(), free_port()
    api = f"http://127.0.0.1:{api_port}"
    test_cfg = {"mixed-port": mixed_port, "allow-lan": False, "mode": "global",
                "log-level": "warning", "external-controller": f"127.0.0.1:{api_port}",
                "proxies": cands}
    cfg_path = os.path.join(work, "config.yaml")
    with open(cfg_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(test_cfg, f, allow_unicode=True, sort_keys=False)

    logf = open(os.path.join(work, "kernel.log"), "wb")
    proc = subprocess.Popen([mihomo, "-d", work, "-f", cfg_path],
                            stdout=logf, stderr=subprocess.STDOUT)
    try:
        started = False
        for _ in range(45):
            if proc.poll() is not None:
                break
            try:
                urllib.request.urlopen(api + "/version", timeout=2).read()
                started = True
                break
            except urllib.error.HTTPError:
                started = True
                break
            except Exception:
                time.sleep(1)
        if not started:
            logf.flush()
            tail = open(os.path.join(work, "kernel.log"), encoding="utf-8", errors="ignore").read()[-600:]
            print(f"❌ mihomo 启动失败（退出码 {proc.poll()}）\n{tail}")
            return 1

        names = [p["name"] for p in cands]

        def probe(n):
            q = urllib.parse.urlencode({"url": TEST_URL, "timeout": args.timeout})
            try:
                with urllib.request.urlopen(
                        f"{api}/proxies/{urllib.parse.quote(n, safe='')}/delay?{q}",
                        timeout=max(10, args.timeout // 1000 + 5)) as f:
                    return n, json.load(f).get("delay", -1)
            except Exception:
                return n, -1

        alive = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            for i, (n, d) in enumerate(ex.map(probe, names), 1):
                if d and d > 0:
                    alive.append((d, n))
                if i % 300 == 0:
                    print(f"  {i}/{len(names)} 存活 {len(alive)}", flush=True)
        alive.sort(key=lambda x: (x[0], x[1]))
        print(f"实测存活 {len(alive)}/{len(names)}")
        if len(alive) < args.min:
            print(f"❌ 存活节点不足 {args.min}（{len(alive)}），保留旧 {os.path.basename(args.output)}")
            return 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        logf.close()

    by_name = {p["name"]: p for p in cands}
    delay_of = {n: ms for ms, n in alive}
    chosen = []
    seen = set()
    for ms, n in alive:
        if n in seen:
            continue
        seen.add(n)
        p = dict(by_name[n])
        chosen.append(p)
        if len(chosen) >= args.limit:
            break
    # 2026-12-31：GitHub Actions 海外 runner 测不到 HK（HK 存活恒为 0），但手机用户在国内 HK 可用。
    # 这里用 Duan 本机实测后提交的 phone-hk-extra.yaml 给 HK 留兜底名额：测到的 HK 不足 hk_quota 时，
    # 用 extras 里的 HK 节点补到名额上限（总数仍不超过 limit，从末尾非 HK 节点腾位置）。
    hk_quota = max(0, int(args.hk_quota))
    hk_have = sum(1 for p in chosen if region_of(p["name"]) == "HK")
    hk_added = 0
    if hk_quota and hk_have < hk_quota and os.path.isfile(args.hk_extra):
        try:
            extra_doc = yaml.safe_load(open(args.hk_extra, encoding="utf-8")) or []
        except Exception as e:
            print(f"⚠️ 读取 HK 兜底清单失败（忽略）：{e}")
            extra_doc = []
        hk_added = merge_hk_extra(chosen, extra_doc, args.limit, hk_quota)
        if hk_added:
            print(f"➕ HK 兜底：实测 {hk_have} + 兜底清单 {hk_added}（名额 {hk_quota}）")
    doc = build_doc(chosen)
    tmp = args.output + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER)
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False)
    ok, err = validate(mihomo, tmp)
    if not ok:
        try:
            os.remove(tmp)
        except OSError:
            pass
        print(f"❌ phone.yaml 自校验失败：{err}")
        return 1
    os.replace(tmp, args.output)
    regions = {}
    for p in chosen:
        nm = str(p.get("name", ""))
        code = "??"
        for c, rx in REGION_RES:
            if rx.search(nm):
                code = c
                break
        regions[code] = regions.get(code, 0) + 1
    print(f"✅ 写入 {args.output}：{len(chosen)} 节点，"
          f"延迟 {delay_of[chosen[0]['name']]}~{delay_of[chosen[-1]['name']]}ms，"
          f"地区 {regions}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
