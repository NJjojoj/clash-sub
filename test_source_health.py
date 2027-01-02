# -*- coding: utf-8 -*-
"""A2 单源健康度离线单测：不联网、不起内核，只测历史更新、降权判据与配额/排序。

运行：python test_source_health.py
（沙箱环境下用改名副本跑 python；需真实 TMP/TEMP）
"""
import io
import json
import os
import re
import sys
import tempfile
import contextlib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# 导入 refresh 前先把 mihomo 指到一个存在的占位文件、仓库目录指到临时目录，
# 避免模块级 get_mihomo() 触发 Verge 探测/下载逻辑。
_TMP = tempfile.mkdtemp(prefix="clashsub-test-")
os.environ["MIHOMO_BIN"] = os.path.join(_TMP, "dummy-mihomo.exe")
open(os.environ["MIHOMO_BIN"], "wb").close()
os.environ["CLASH_SUB_REPO"] = _TMP
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refresh  # noqa: E402

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("  ✅ " if cond else "  ❌ ") + name)


def run_round(health, kept, verified, now=None):
    if now:
        real = refresh.time.strftime
        refresh.time.strftime = lambda *a, **kw: now
        try:
            return refresh.update_health(health, kept, verified)
        finally:
            refresh.time.strftime = real
    return refresh.update_health(health, kept, verified)


# 1) 连续 0 存活达到阈值 → 降权
h = {}
d = []
for i in range(refresh.ZERO_DEMOTE):
    d = run_round(h, {"snakem982": 60}, {"snakem982": 0}, now=f"2026-12-25 0{i}:00")
check("连续 3 轮 0 存活触发降权", h["snakem982"]["demoted"] is True and i == refresh.ZERO_DEMOTE - 1 and "snakem982" in d)

# 2) 测出存活即复位并解除降权
d = run_round(h, {"snakem982": 40}, {"snakem982": 5}, now="2026-12-25 03:00")
check("有存活复位 streak 与 demoted", h["snakem982"]["zero_streak"] == 0 and h["snakem982"]["demoted"] is False and d == [])

# 3) 存活率计算
h2 = {}
run_round(h2, {"komeiji6": 10}, {"komeiji6": 2}, now="2026-12-25 04:00")
check("存活率 = 复验存活/去重保留", h2["komeiji6"]["recent"][-1]["rate"] == 20.0)
run_round(h2, {"komeiji6": 0}, {"komeiji6": 0}, now="2026-12-25 05:00")
check("保留为 0 时存活率记 0", h2["komeiji6"]["recent"][-1]["rate"] == 0.0)

# 4) 历史条目按 HISTORY_KEEP 截断
for i in range(refresh.HISTORY_KEEP + 3):
    run_round(h2, {"komeiji6": 10}, {"komeiji6": 1}, now=f"2026-12-25 06:{i:02d}")
check("历史保留最近 HISTORY_KEEP 轮", len(h2["komeiji6"]["recent"]) == refresh.HISTORY_KEEP)

# 5) 配额与排序
q = refresh.QUOTA
check("降权源配额压到 DEMOTE_QUOTA",
      refresh.effective_quota("snakem982", {"snakem982"}) == refresh.DEMOTE_QUOTA)
check("健康源用表内配额", refresh.effective_quota("komeiji6", set()) == q["komeiji6"])
check("未登记源用默认配额", refresh.effective_quota("nosuch", set()) == refresh.DEFAULT_QUOTA)
order = refresh.ordered_sources({"anaer"})
check("降权源排到最末且其余保持原序",
      order[-1] == "anaer" and order[:-1] == [k for k in refresh.SOURCES if k != "anaer"])

# 6) 落盘往返 + 缺失文件按空历史
refresh.save_health(h)
back = refresh.load_health()
check("健康度历史落盘可回读", back["snakem982"]["recent"][-1]["kept"] == 40)
refresh.REPO = os.path.join(_TMP, "no-such-dir")
check("历史文件缺失按空历史起算", refresh.load_health() == {})
refresh.REPO = _TMP

# 7) 源表收编核对：新增两源与其配额
check("komeiji6 已入源表（配额 100）", "komeiji6" in refresh.SOURCES and q["komeiji6"] == 100)
check("oversizexl 已入源表（配额 150）", "oversizexl" in refresh.SOURCES and q["oversizexl"] == 150)

# 8) US 源与 US 名识别（2026-12-27 第二轮补 US 源）
check("cbusifabcap_meta 已入源表（配额 1000）",
      "cbusifabcap_meta" in refresh.SOURCES and q["cbusifabcap_meta"] == 1000)
check("US 名识别：旗帜/中文/编号/USA 都认",
      refresh.is_us_name("🇺🇸US_118|5.9MB/s") and refresh.is_us_name("美国 洛杉矶 01")
      and refresh.is_us_name("US-01") and refresh.is_us_name("USA Node"))
check("US 名识别：不误伤 Russia/Belarus/AUS",
      not refresh.is_us_name("Russia 01") and not refresh.is_us_name("Belarus")
      and not refresh.is_us_name("AUS Sydney 01"))

# 9) 第三轮补 US 源（含本地存活 US hysteria 的源）
for _k, _q in (("ruk1ng", 400), ("barabama_cfmem", 100), ("ssrsub", 300),
               ("sakha_clash", 600), ("chengaopan_us", 150)):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)

# 10) 2026-12-28 全池补源（HK/TW 优先 + JP/SG/DE/GB/CA/NL/FR/KR/AU）
for _k, _q in (("au_hk_c", 200), ("au_tw_c", 100), ("vpntop", 300), ("metafetch", 300),
               ("sharedaily", 300), ("freeharbor", 100), ("nilvox", 400), ("freehub", 250),
               ("crawler", 300), ("zhiweide", 300), ("awwy1222", 71)):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)

# 11) ws-opts.headers 空值清洗（2026-12-28 metafetch/nilvox 触发内核 fatal：filed ws-opts.headers[Host] invalid）
_p = refresh.clean({"name": "x", "type": "vmess", "server": "1.2.3.4", "port": 443, "uuid": "u",
                    "ws-opts": {"path": "/ws", "headers": {"Host": "", "X-Test": "ok"}}})
check("ws-opts.headers 空值被剔除", bool(_p) and _p["ws-opts"]["headers"] == {"X-Test": "ok"})

# 12) 2026-12-28 二轮补源 + HK/TW 管线修复
for _k, _q in (("clashnodefree", 500), ("leidahub", 300), ("sun9426", 300), ("psu_hk", 50),
               ("au_hk_byc", 100), ("au_tw_byc", 50), ("clashfree", 100),
               ("kris_hk", 50), ("kris_tw_byc", 50)):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)
check("源标签地区识别：au_hk_c→HK、au_tw_c→TW、kris_tw_res→TW、psu_hk→HK",
      refresh.src_region("au_hk_c") == "HK" and refresh.src_region("au_tw_c") == "TW"
      and refresh.src_region("kris_tw_res") == "TW" and refresh.src_region("psu_hk") == "HK")
check("源标签地区识别：au1rxx_all / clashnodefree 不误判",
      refresh.src_region("au1rxx_all") is None and refresh.src_region("clashnodefree") is None)
check("HK/TW 名识别：HK 保送 / TW 保送 / 香港 / 台湾",
      refresh.HKTW_NAME_RE.search("🇭🇰 HK 保送 01") and refresh.HKTW_NAME_RE.search("🇨🇳台 TW 保送 01")
      and refresh.HKTW_NAME_RE.search("香港19") and refresh.HKTW_NAME_RE.search("台湾1")
      and not refresh.HKTW_NAME_RE.search("🇺🇸 US Washington 7ms #01"))

# 13) 2026-12-29 全地区补源（HK 优先 + 按国家分文件 + 通用大源）+ 地区保送扩到全部地区
for _k, _q in (("kris_res_hk", 50), ("redeyehare_hk", 100), ("such757_hk", 50),
               ("hezhanlei_hk", 50), ("mqgg_hk", 50), ("chenze_hk", 50), ("sumber_hk", 20),
               ("such757_tw", 50), ("such757_jp", 120), ("such757_sg", 200),
               ("such757_de", 150), ("such757_gb", 100), ("such757_kr", 50),
               ("such757_fr", 100), ("such757_nl", 150), ("such757_ca", 100),
               ("such757_au", 30), ("such757_in", 30),
               ("snapdragon_extra", 800), ("wzm_freesub", 550), ("wzm_yoyapai", 400),
               ("wzm_nodetoolbox", 80), ("mfuu_sub", 200), ("latifangren_all", 600)):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)
check("HK 专用源排在源表最前（保送优先占坑）",
      list(refresh.SOURCES)[:7] == ["kris_res_hk", "redeyehare_hk", "such757_hk",
                                    "hezhanlei_hk", "mqgg_hk", "chenze_hk", "sumber_hk"])
_extra = {c: cap for c, _pat, cap in refresh.REGION_EXTRA_PATS}
check("地区保送覆盖全部地区且 HK 上限提到 900、JP/SG 提到 300",
      _extra.get("HK") == 900 and _extra.get("TW") == 200
      and _extra.get("JP") == 300 and _extra.get("SG") == 300
      and all(_extra.get(c) == 60 for c in ("KR", "DE", "GB", "NL", "FR", "CA", "AU", "IN")))
_pat = {c: p for c, p, _cap in refresh.REGION_EXTRA_PATS}
check("地区保送正则：JP/SG/DE/GB/IN 识别且不误伤 US",
      all(re.search(_pat[c], name, re.I) for c, name in (
          ("JP", "🇯🇵 JP Tokyo 01"), ("SG", "🇸🇬 SG 新加坡 01"), ("DE", "🇩🇪 DE 德国 01"),
          ("GB", "🇬🇧 GB London 01"), ("IN", "🇮🇳 IN Mumbai 01")))
      and not any(re.search(_pat[c], "🇺🇸 US Washington 7ms #01", re.I) for c in _pat))

# 14) 2026-12-29 再扩源（通用高质量源 7 个；by-country 克隆仓与陈旧源已剔除）
for _k, _q in (("itxve_nodeshare", 300), ("itxve_clashnode", 100), ("itxve_merge", 80),
               ("zyqqai_subout", 250), ("xifan001", 160), ("shifeiquan", 220),
               ("nostalume_merged", 200)):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)
check("2026-12-29 再扩源后 HK 专用源仍排最前",
      all(k in refresh.SOURCES for k in ("itxve_nodeshare", "itxve_clashnode", "itxve_merge",
                                         "zyqqai_subout", "xifan001", "shifeiquan", "nostalume_merged"))
      and list(refresh.SOURCES)[:7] == ["kris_res_hk", "redeyehare_hk", "such757_hk",
                                        "hezhanlei_hk", "mqgg_hk", "chenze_hk", "sumber_hk"])

# 15) 2026-12-30 再扩源（maker1305 净增 567 加密节点）
for _k, _q in (("maker1305", 600),):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)
# 15b) 2026-12-30 手机扩源（zzxlove8：HK/TW 净增 118 个、本机存活 4 个）
for _k, _q in (("zzxlove8", 50),):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)
check("2026-12-31 HK 扩源后源表 119 个且 HK 专用源仍排最前、新增 4 个 HK 源紧随其后",
      len(refresh.SOURCES) == 119
      and list(refresh.SOURCES)[:11] == ["kris_res_hk", "redeyehare_hk", "such757_hk",
                                         "hezhanlei_hk", "mqgg_hk", "chenze_hk", "sumber_hk",
                                         "xjins_hk", "money_hk", "fansiphone_hk", "txmiao_hk"])

# 15c) 2026-12-31 HK 扩源（xjins_hk/money_hk/fansiphone_hk/txmiao_hk）+ HK 保送/单源上限放宽
for _k, _q in (("xjins_hk", 200), ("money_hk", 120), ("fansiphone_hk", 50), ("txmiao_hk", 50)):
    check(f"{_k} 已入源表（配额 {_q}）", _k in refresh.SOURCES and q[_k] == _q)
check("HK 源标签识别：xjins_hk/money_hk/fansiphone_hk/txmiao_hk 都判为 HK",
      all(refresh.src_region(k) == "HK" for k in ("xjins_hk", "money_hk", "fansiphone_hk", "txmiao_hk")))
check("HK/TW 单源豁免上限 HK_TW_CAP=250（容纳 xjins_hk 的 154 个 HK）",
      refresh.HK_TW_CAP == 250)

# 16) vmess 空 cipher 归一化为 auto（2026-12-29 itxve_merge/nilvox 空 cipher 触发内核 fatal）
_v = refresh.clean({"name": "v", "type": "vmess", "server": "1.2.3.4", "port": 443,
                    "uuid": "u", "cipher": ""})
check("vmess 空 cipher 补 auto", bool(_v) and _v.get("cipher") == "auto")
_v2 = refresh.clean({"name": "v", "type": "vmess", "server": "1.2.3.4", "port": 443,
                     "uuid": "u", "cipher": "aes-128-gcm"})
check("vmess 已有 cipher 保持不变", bool(_v2) and _v2.get("cipher") == "aes-128-gcm")

# 17) 2026-12-31 源体检：停用失效源 + source-health.json 每轮落盘
check("停用源都在源表内且不再参与健康度轮转",
      set(refresh.DISABLED_SOURCES) <= set(refresh.SOURCES) and len(refresh.DISABLED_SOURCES) == 17
      and "pawdroid" in refresh.DISABLED_SOURCES and "kris_tw_byc" in refresh.DISABLED_SOURCES)
h3 = {}
run_round(h3, {"pawdroid": 0}, {"pawdroid": 0}, now="2026-12-31 00:00")
check("停用源不写入 source-history", "pawdroid" not in h3)
refresh.REPO = _TMP
refresh.save_source_health(
    {"snakem982": {"status": 200, "bytes": 1000, "secs": 0.5, "error": ""},
     "kris_tw_byc": {"status": 404, "bytes": 0, "secs": 0.1, "error": "HTTP 404"}},
    {"snakem982": 62})
_sh = json.load(open(os.path.join(_TMP, "source-health.json"), encoding="utf-8"))
check("source-health.json 字段与失败源统计正确",
      _sh["ok"] + _sh["bad"] == _sh["total"]
      and _sh["total"] == len(refresh.SOURCES) - len(refresh.DISABLED_SOURCES)
      and _sh["ok"] == 1 and _sh["bad"] == _sh["total"] - 1
      and "kris_tw_byc" not in {r["name"] for r in _sh["sources"]}
      and any(r["name"] == "snakem982" and r["nodes"] == 62 and r["status"] == 200
              for r in _sh["sources"]))

n_bad = sum(1 for _, ok in PASS if not ok)
print(f"\n{len(PASS) - n_bad}/{len(PASS)} OK")
sys.exit(1 if n_bad else 0)
