# -*- coding: utf-8 -*-
"""
免费 Clash 节点一键筛选 v2：抓取多源 → mihomo 实测 → 真实外网复验 → 按国家拆分输出。
双模式：
  - 本机（Windows）：用 Clash Verge 内置 mihomo，跑完自动 push GitHub
  - GitHub Actions：自动下载 linux mihomo，由 workflow 负责 commit/push
用法：python refresh.py            （本机模式）
      python refresh.py --github   （Actions 模式，不 push，由 workflow commit）
输出：
  clash-verified.yaml   全量可用订阅（加密+明文）
  clash-<国家码>.yaml   按国家拆分
  manifest.json         元数据（更新时间/统计/各源存留率）
依赖：pyyaml
"""
import os, re, sys, ssl, json, time, base64, shutil, subprocess, urllib.request, urllib.error, urllib.parse
import concurrent.futures
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
GITHUB_MODE = "--github" in sys.argv

# ---------- mihomo 定位：本机 Verge 内核 / Actions 下载 linux 版 ----------
def get_mihomo():
    env = os.environ.get("MIHOMO_BIN")
    if env and os.path.exists(env):
        return env
    win = r"C:\Program Files\Clash Verge\verge-mihomo.exe"
    if os.path.exists(win):
        return win
    # Actions / Linux：下载 linux 版
    bin_dir = os.path.join(HERE, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    exe = os.path.join(bin_dir, "mihomo")
    if os.path.exists(exe):
        return exe
    import platform
    if platform.system() == "Windows":
        return win  # 找不到就交给调用方报错
    url = "https://github.com/MetaCubeX/mihomo/releases/download/v1.19.34/mihomo-linux-amd64-compatible-v1.19.34.gz"
    gz = os.path.join(bin_dir, "mihomo.gz")
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    for m in ["", "https://hk.gh-proxy.com/"]:
        try:
            req = urllib.request.Request(m + url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120, context=ctx) as r:
                open(gz, "wb").write(r.read())
            import gzip
            with gzip.open(gz, "rb") as f_in, open(exe, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            os.chmod(exe, 0o755)
            os.remove(gz)
            return exe
        except Exception:
            continue
    raise SystemExit("❌ 下载 mihomo linux 版失败")

MIHOMO = get_mihomo()
MIXED_PORT = 7894
API_PORT = 9094
API = f"http://127.0.0.1:{API_PORT}"
TEST_URL = "http://www.gstatic.com/generate_204"
REPO = os.environ.get("CLASH_SUB_REPO", r"D:\临时中间文件\clash-sub-repo")

# ---------- 订阅源（实测维护勤的公开源） ----------
SOURCES = {
    "rad_all":     "https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main/all/clash.yaml",
    "zhuhaiuk":    "https://raw.githubusercontent.com/zhuhaiuk/free-nodes/main/clash_config.yaml",
    "ermaozi":     "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/clash.yml",
    "snakem982":   "https://raw.githubusercontent.com/snakem982/proxypool/main/source/clash-meta-2.yaml",
    "au1rxx":      "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/clash.yaml",
    "kooker":      "https://raw.githubusercontent.com/kooker/FreeSubsCheck/main/all.yaml",
    "pawdroid":    "https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
    "au1rxx_all":  "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/all-verified/clash-0001.yaml",
    # 截图清单验活可用（2026-12-12）
    "anaer":       "https://raw.githubusercontent.com/anaer/Sub/main/clash.yaml",
    "vxiaov":      "https://raw.githubusercontent.com/vxiaov/free_proxies/main/clash/clash.provider.yaml",
    "datiya":      "https://free.datiya.com/uploads/20261210-clash.yaml",
    "xrayfree":    "https://www.xrayvip.com/free.yaml",
    "free18":      "https://raw.githubusercontent.com/free18/v2ray/main/c.yaml",
}
MIRRORS = ["", "https://hk.gh-proxy.com/", "https://gh-proxy.com/"]

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) clash-verge/2.0"


class QuotedDumper(yaml.SafeDumper):
    """所有字符串强制加单引号。

    必须这么做：PyYAML 会把 short-id: "09" 输出成不加引号的 09，
    Go 的 yaml 解析器按 YAML 1.1 把它当八进制整数，超过位数就报
    "invalid REALITY short ID"，导致整个配置文件加载失败。
    """
    pass


QuotedDumper.add_representer(
    str, lambda dumper, s: dumper.represent_scalar("tag:yaml.org,2002:str", s, style="'")
)


def dump_yaml(obj, stream):
    yaml.dump(obj, stream, Dumper=QuotedDumper, allow_unicode=True, sort_keys=False)


def fetch(url, tries=3):
    for attempt in range(tries):
        for m in MIRRORS:
            u = m + url if m else url
            try:
                req = urllib.request.Request(u, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=40, context=ctx) as r:
                    d = r.read()
                if len(d) > 500:
                    return d
            except Exception:
                continue
        time.sleep(2)
    return None


def parse_proxies(raw):
    """解析 clash yaml 的 proxies 列表；Pawdroid 的 sub 是 base64 v2ray 链接，解码后按行解析。"""
    txt = raw.decode("utf-8", "ignore")
    # base64 v2ray 订阅：解码后每行一个 vmess:// vless:// ss:// trojan:// 分享链接
    if not txt.lstrip().startswith("#") and "proxies:" not in txt[:2000]:
        try:
            dec = base64.b64decode("".join(txt.split())).decode("utf-8", "ignore")
            if "://" in dec:
                return links_to_proxies(dec)
        except Exception:
            pass
    try:
        d = yaml.safe_load(txt)
        if isinstance(d, dict) and isinstance(d.get("proxies"), list):
            return [p for p in d["proxies"] if isinstance(p, dict) and p.get("server") and p.get("type")]
    except Exception:
        pass
    out = []
    m = re.search(r"^proxies:\s*$", txt, re.M)
    if not m:
        return out
    rest = txt[m.end():]
    m2 = re.search(r"^(?![ \t\-#])\S", rest, re.M)
    block = rest[:m2.start()] if m2 else rest
    for chunk in re.split(r"\n(?=\s*-\s)", block):
        s = chunk.strip()
        if not s.startswith("-"):
            continue
        s = s[1:].strip()
        try:
            o = yaml.safe_load(s) if s.startswith("{") else yaml.safe_load("\n".join("  " + l for l in s.split("\n")))
            if isinstance(o, dict) and o.get("server") and o.get("type"):
                out.append(o)
        except Exception:
            pass
    return out


def links_to_proxies(dec):
    """v2ray 分享链接 → clash 节点（vmess/vless/ss/trojan）。"""
    out = []
    for line in dec.splitlines():
        line = line.strip()
        if "://" not in line:
            continue
        try:
            if line.startswith("vmess://"):
                import json as _j
                b = line[8:].split("#")[0]
                d = _j.loads(base64.b64decode(b + "=" * (-len(b) % 4)).decode())
                out.append({"name": d.get("ps", "vmess"), "type": "vmess", "server": d.get("add"),
                            "port": int(d.get("port", 0)), "uuid": d.get("id"),
                            "alterId": int(d.get("aid", 0)), "cipher": d.get("sc", "auto"),
                            "network": d.get("net", "ws"), "tls": "tls" if d.get("tls") == "tls" else "",
                            "ws-opts": ({"path": d["path"], "headers": {"Host": d["host"]}}
                                        if d.get("path") else {})})
            elif line.startswith("vless://"):
                u, _, frag = line[8:].partition("#")
                u = u.split("?")[0]
                server, port, _id = u.split(":", 2)[0], int(u.split(":")[1]), u.split(":", 2)[2]
                p = {"name": (frag or "vless").replace("%20", " ")[:40], "type": "vless",
                     "server": server, "port": port, "uuid": _id, "tls": False}
                q = urllib.parse.parse_qs(u.split("?", 1)[1]) if "?" in line[8:] else {}
                if q.get("type") == ["ws"]:
                    p["network"] = "ws"
                    p["ws-opts"] = {"path": (q.get("path", [""])[0] or "/"), "headers": {"Host": (q.get("host", [""])[0])}}
                if q.get("security") == ["reality"]:
                    p["tls"] = True
                    p["servername"] = q.get("sni", [server])[0]
                    p["reality-opts"] = {"public-key": q.get("pbk", [""])[0], "short-id": q.get("sid", [""])[0]}
                out.append(p)
            elif line.startswith("trojan://"):
                u, _, frag = line[9:].partition("#")
                server, port = u.split(":", 1)[0], int(u.split(":", 1)[1].split("?")[0])
                p = {"name": (frag or "trojan")[:40], "type": "trojan", "server": server,
                     "port": port, "password": u.split(":", 2)[2].split("?")[0], "tls": True}
                out.append(p)
            elif line.startswith("ss://"):
                # 两种形式：ss://base64(method:password)@host:port 或 ss://base64(method:password@host:port)
                import base64 as _b64
                b = line[5:].split("#")[0].split("?")[0]
                try:
                    if b.count(".") == 3 and ":" in b:  # userinfo@host:port
                        userinfo, hostport = b.rsplit("@", 1)
                        method, pwd = _b64.b64decode(userinfo + "==").decode().split(":", 1)
                        server, port = hostport.rsplit(":", 1)
                        port = int(port)
                    else:
                        dec = _b64.b64decode(b + "=" * (-len(b) % 4)).decode()
                        method, rest = dec.split(":", 1)
                        server, port = rest.rsplit(":", 1)
                        pwd = rest.split(":", 1)[1].rsplit(":", 1)[0]
                        port = int(port)
                    out.append({"name": (line.split("#", 1)[1] if "#" in line else "ss")[:40],
                                "type": "ss", "server": server, "port": port,
                                "cipher": method, "password": pwd})
                except Exception:
                    continue
        except Exception:
            continue
    return out


def clean(p):
    # 脱敏占位符密码（vxiaov 源 ss 节点密码是 {{SECRET_xxx}}，连不上，直接丢）
    pw = str(p.get("password", "") or "")
    if "{{" in pw or "SECRET_" in pw:
        return None
    ro = p.get("reality-opts")
    if isinstance(ro, dict):
        sid = str(ro.get("short-id", "") or "")
        if sid and not (re.fullmatch(r"[0-9a-fA-F]{2,16}", sid) and len(sid) % 2 == 0):
            return None
    try:
        p["port"] = int(p["port"])
    except Exception:
        return None
    if p.get("type") == "vless" and not p.get("flow"):
        p.pop("flow", None)
    return p


def build_groups(enc_names, plain_names, cc_names):
    """按地区池分组（借鉴 sunmiao4458 的设计）。cc_names: 国家码 -> [节点名]。"""
    def pool(cc, label):
        return {"name": label, "type": "url-test", "proxies": cc_names.get(cc, []),
                "url": TEST_URL, "interval": 300, "tolerance": 60}

    groups = [
        {"name": "🚀 节点选择", "type": "select",
         "proxies": ["♻️ 自动选择", "🔒 加密节点", "⚠️ 明文代理", "DIRECT"] + enc_names},
        {"name": "♻️ 自动选择", "type": "url-test", "proxies": enc_names or plain_names,
         "url": TEST_URL, "interval": 300, "tolerance": 60},
        {"name": "🔒 加密节点", "type": "select", "proxies": ["♻️ 自动选择"] + enc_names},
        {"name": "⚠️ 明文代理", "type": "select", "proxies": ["DIRECT"] + plain_names},
        pool("HK", "🇭🇰 香港池"),
        pool("JP", "🇯🇵 日本池"),
        pool("TW", "🇨🇳 台湾池"),
        pool("US", "🇺🇸 美国池"),
        pool("SG", "🇸🇬 新加坡池"),
        {"name": "🤖 AI 服务", "type": "url-test",
         "proxies": [n for n in enc_names if any(c in n for c in ("US", "JP", "TW", "SG", "HK"))] or enc_names,
         "url": "https://www.openai.com/cdn-cgi/trace", "interval": 300},
        {"name": "🌍 国外媒体", "type": "select", "proxies": ["🚀 节点选择", "♻️ 自动选择", "DIRECT"]},
        {"name": "📲 电报消息", "type": "select", "proxies": ["🚀 节点选择", "♻️ 自动选择", "DIRECT"]},
        {"name": "🐟 漏网之鱼", "type": "select", "proxies": ["🚀 节点选择", "DIRECT"]},
    ]
    return [g for g in groups if g.get("proxies")]


def validate(fn):
    """生成后自校验：mihomo -t 语法检查 + 关键结构检查。
    -t 遇到 GEOIP 规则会找 geoip.metadb，找不到就联网下载（会超时），
    所以显式指定一个已有 geoip.metadb 的数据目录。
    """
    # 校验需要 GEOIP 数据库：本机在 run/，Actions 里脚本 checkout 到仓库根目录（geoip.metadb 已提交）
    data_dir = HERE
    for cand in (os.path.join(HERE, "run"), os.path.join(HERE, "_work")):
        if os.path.exists(os.path.join(cand, "geoip.metadb")):
            data_dir = cand
            break
    r = subprocess.run([MIHOMO, "-t", "-d", data_dir, "-f", fn],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        return False, (r.stderr or r.stdout or "")[-500:]
    data = yaml.safe_load(open(fn, encoding="utf-8"))
    for key in ("proxies", "proxy-groups", "rules"):
        if not data.get(key):
            return False, f"missing key: {key}"
    names = [p["name"] for p in data["proxies"]]
    if len(names) != len(set(names)):
        return False, "duplicate proxy names"
    return True, ""


def main():
    print("[1/5] 抓取订阅源（并发）")
    allp, seen, stat = [], set(), {}

    def grab(item):
        k, u = item
        return k, fetch(u)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        raws = dict(ex.map(grab, SOURCES.items()))
    # 每个源封顶，防止 rad_all 一家 8000+ 拖垮测试（按源优先级排序）
    CAP = 1500
    for k, u in SOURCES.items():
        raw = raws.get(k)
        if not raw:
            print(f"  ❌ {k} 取不到"); stat[k] = 0; continue
        ps = parse_proxies(raw)
        kept = 0
        for p in ps[:1200]:  # 单源最多 1200 个，避免超长源拖慢全局
            key = (str(p.get("type")), str(p.get("server")), str(p.get("port")), str(p.get("uuid", "") or p.get("password", "")))
            if key in seen:
                continue
            seen.add(key)
            p = clean(p)
            if not p:
                continue
            p["name"] = f"{k}-{kept:04d}"
            allp.append(p); kept += 1
        stat[k] = kept
        print(f"  ✅ {k:<12} {len(raw)/1024:>7.0f}KB  去重保留 {kept}")
    if len(allp) > 3000:
        allp = allp[:3000]
        print(f"  ⚠️ 节点总数 {len(allp)}，已封顶 3000（保证刷新速度）")

    print(f"[2/5] 启动内核测试 {len(allp)} 个节点")
    work = os.path.join(HERE, "_work")
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work, exist_ok=True)
    test_cfg = {"mixed-port": MIXED_PORT, "allow-lan": False, "mode": "global",
                "log-level": "warning", "external-controller": f"127.0.0.1:{API_PORT}",
                "proxies": allp}
    cfg_path = os.path.join(work, "config.yaml")
    with open(cfg_path, "w", encoding="utf-8") as f:
        dump_yaml(test_cfg, f)

    log_path = os.path.join(work, "kernel.log")
    logf = open(log_path, "wb")
    proc = subprocess.Popen([MIHOMO, "-d", work, "-f", cfg_path],
                            stdout=logf, stderr=subprocess.STDOUT)
    try:
        started = False
        last_err = None
        for _ in range(60):
            if proc.poll() is not None:
                break
            try:
                urllib.request.urlopen(API + "/version", timeout=2).read()
                started = True
                break
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"
                time.sleep(1)
        if not started:
            logf.flush()
            tail = open(log_path, encoding="utf-8", errors="ignore").read()[-800:]
            print("❌ 内核没起来（退出码 %r，最后错误 %s）\n%s" % (proc.poll(), last_err, tail))
            return

        proxies = json.load(urllib.request.urlopen(API + "/proxies", timeout=15))["proxies"]
        skip = {"Selector", "URLTest", "Fallback", "LoadBalance", "Relay", "Direct", "Reject", "Compatible", "Pass", "RejectDrop"}
        names = [n for n, v in proxies.items() if v.get("type") not in skip]

        print("[3/5] 逐个测延迟")
        def t(n):
            q = urllib.parse.urlencode({"url": TEST_URL, "timeout": 3000})
            try:
                with urllib.request.urlopen(f"{API}/proxies/{urllib.parse.quote(n, safe='')}/delay?{q}", timeout=9) as f:
                    return n, json.load(f).get("delay", -1)
            except Exception:
                return n, -1
        alive = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=128) as ex:
            for i, (n, d) in enumerate(ex.map(t, names), 1):
                if d > 0:
                    alive.append((d, n))
                if i % 500 == 0:
                    print(f"    {i}/{len(names)}  可用 {len(alive)}", flush=True)
        alive.sort()
        print(f"    可连通 {len(alive)}/{len(names)}")
        if not alive:
            print("❌ 一个可用节点都没有，稍后重试"); return
        # 只复验延迟最低的前 250 个（外网逐个串行往返是最大瓶颈）
        alive = alive[:250]

        print(f"[4/5] 外网复验（前 {len(alive)} 个，取国家码+连通性）")
        def set_sel(name):
            req = urllib.request.Request(API + "/proxies/GLOBAL", data=json.dumps({"name": name}).encode(),
                                         method="PUT", headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=5).read()
        op = urllib.request.build_opener(urllib.request.ProxyHandler(
            {"http": f"http://127.0.0.1:{MIXED_PORT}", "https": f"http://127.0.0.1:{MIXED_PORT}"}))
        verified = []
        for ms, n in alive:
            try:
                set_sel(n)
                # 一次 ip-api 请求：既验证外网连通，又拿出口国家码（原 youtube+ip-api 两次合成一次）
                j = json.loads(op.open("http://ip-api.com/json?fields=status,countryCode,city", timeout=8).read().decode())
                if j.get("status") == "success":
                    verified.append({"name": n, "ms": ms, "cc": j.get("countryCode", "XX"), "city": j.get("city", "")})
            except Exception:
                pass
        print(f"    真实可用 {len(verified)}/{len(alive)}")
        if not verified:
            print("❌ 复验全挂，稍后重试"); return
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        logf.close()

    print("[5/5] 生成订阅（全量 + 按国家拆分 + manifest）")
    FLAG = {"US": "🇺🇸", "NL": "🇳🇱", "IT": "🇮🇹", "DE": "🇩🇪", "TW": "🇨🇳台", "HK": "🇭🇰", "CA": "🇨🇦",
            "FR": "🇫🇷", "JP": "🇯🇵", "GB": "🇬🇧", "RO": "🇷🇴", "PL": "🇵🇱", "SG": "🇸🇬", "KR": "🇰🇷",
            "RU": "🇷🇺", "TR": "🇹🇷", "VN": "🇻🇳", "IN": "🇮🇳", "AU": "🇦🇺", "BR": "🇧🇷", "SE": "🇸🇪",
            "FI": "🇫🇮", "CH": "🇨🇭", "AT": "🇦🇹", "ES": "🇪🇸", "NO": "🇳🇴", "DK": "🇩🇰", "IE": "🇮🇪"}
    by_name = {p["name"]: p for p in allp}
    out = []
    cc_names = {}
    for i, v in enumerate(verified, 1):
        p = dict(by_name[v["name"]])
        cc = v["cc"] if v["cc"] != "--" else "XX"
        p["name"] = f"{FLAG.get(cc, '🏴')} {cc} {(v['city'] or '').replace(' ', '')} {v['ms']}ms #{i:02d}"
        out.append(p)
        cc_names.setdefault(cc, []).append(p["name"])

    ENC = {"ss", "vless", "vmess", "trojan", "anytls", "hysteria", "hysteria2", "tuic", "wireguard", "snell"}
    enc = [p["name"] for p in out if p["type"] in ENC]
    plain = [p["name"] for p in out if p["type"] not in ENC]

    rules = ["DOMAIN-SUFFIX,openai.com,🤖 AI 服务", "DOMAIN-SUFFIX,chatgpt.com,🤖 AI 服务",
             "DOMAIN-SUFFIX,anthropic.com,🤖 AI 服务", "DOMAIN-SUFFIX,claude.ai,🤖 AI 服务",
             "DOMAIN-SUFFIX,gemini.google.com,🤖 AI 服务",
             "DOMAIN-KEYWORD,telegram,📲 电报消息", "DOMAIN-SUFFIX,t.me,📲 电报消息",
             "DOMAIN-SUFFIX,youtube.com,🌍 国外媒体", "DOMAIN-SUFFIX,googlevideo.com,🌍 国外媒体",
             "DOMAIN-SUFFIX,netflix.com,🌍 国外媒体", "DOMAIN-SUFFIX,nflxvideo.net,🌍 国外媒体",
             "DOMAIN-SUFFIX,disneyplus.com,🌍 国外媒体",
             "GEOIP,LAN,DIRECT,no-resolve", "GEOIP,CN,DIRECT", "MATCH,🐟 漏网之鱼"]

    today = time.strftime("%Y-%m-%d")
    main_fn = os.path.join(REPO, "clash-verified.yaml")
    doc = {"port": 7890, "socks-port": 7891, "allow-lan": False, "mode": "rule",
           "log-level": "info", "ipv6": False, "proxies": out,
           "proxy-groups": build_groups(enc, plain, cc_names), "rules": rules}
    os.makedirs(REPO, exist_ok=True)
    with open(main_fn, "w", encoding="utf-8") as f:
        f.write(f"# 免费节点实测订阅 · {time.strftime('%Y-%m-%d %H:%M')}\n")
        f.write(f"# 抓取 {len(allp)} 个节点 → 测延迟通过 {len(alive)} → 真实外网复验通过 {len(out)}\n")
        f.write(f"# 加密节点 {len(enc)} 个（推荐）· 明文代理 {len(plain)} 个（勿用于登录/支付）\n\n")
        dump_yaml(doc, f)

    # 按国家拆分
    cc_files = {}
    for cc, ns in cc_names.items():
        if len(ns) < 2:
            continue
        ps = [p for p in out if p["name"] in ns]
        g = build_groups([p["name"] for p in ps if p["type"] in ENC],
                         [p["name"] for p in ps if p["type"] not in ENC], {cc: ns})
        fn = os.path.join(REPO, f"clash-{cc}.yaml")
        sub = {"port": 7890, "socks-port": 7891, "allow-lan": False, "mode": "rule",
               "log-level": "info", "ipv6": False, "proxies": ps, "proxy-groups": g, "rules": rules}
        with open(fn, "w", encoding="utf-8") as f:
            f.write(f"# 按国家拆分 · {FLAG.get(cc, cc)} · {len(ps)} 节点 · {time.strftime('%Y-%m-%d %H:%M')}\n\n")
            dump_yaml(sub, f)
        cc_files[cc] = fn

    # manifest 元数据
    manifest = {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(out), "encrypted": len(enc), "plaintext": len(plain),
        "sources": stat,
        "by_country": {k: len(v) for k, v in sorted(cc_names.items(), key=lambda x: -len(x[1]))},
        "files": {"main": "clash-verified.yaml", "by_country": {k: os.path.basename(v) for k, v in cc_files.items()}},
        "address": "https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml",
    }
    with open(os.path.join(REPO, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    ok, err = validate(main_fn)
    if not ok:
        print(f"❌ 自校验失败：{err}")
        return
    print(f"✅ 自校验通过")
    print(f"   全量 {len(out)} 节点（加密 {len(enc)} / 明文 {len(plain)}）→ {main_fn}")
    for cc, fn in cc_files.items():
        print(f"   {FLAG.get(cc, cc)} {cc}: {os.path.basename(fn)}")

    if not GITHUB_MODE:
        push_to_github(main_fn)


def push_to_github(fn):
    """本机模式：推送 clash-sub 仓库（Verge 远程订阅自动更新）。"""
    import subprocess
    try:
        env = dict(os.environ, https_proxy="http://127.0.0.1:7897", http_proxy="http://127.0.0.1:7897")
        subprocess.run(["git", "add", "-A"], cwd=REPO, check=True, env=env, capture_output=True, timeout=60)
        subprocess.run(["git", "-c", "user.name=NJjojoj", "-c",
                        "user.email=njjojoj@users.noreply.github.com", "commit", "-m",
                        f"auto refresh {time.strftime('%Y-%m-%d %H:%M')}"],
                       cwd=REPO, check=True, env=env, capture_output=True, timeout=60)
        subprocess.run(["git", "push", "https://github.com/NJjojoj/clash-sub.git", "HEAD:main"],
                       cwd=REPO, check=True, env=env, capture_output=True, timeout=120)
        print("   ✅ 已推送：https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml")
    except Exception as e:
        print(f"   ⚠️ 推送失败（不影响本地文件）：{e}")


if __name__ == "__main__":
    main()
