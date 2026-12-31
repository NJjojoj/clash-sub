# -*- coding: utf-8 -*-
"""
免费 Clash 节点一键筛选 v2：抓取多源 → mihomo 实测 → 真实外网复验 → 合并为单一订阅。
双模式：
  - 本机（Windows）：用 Clash Verge 内置 mihomo，跑完自动 push GitHub
  - GitHub Actions：自动下载 linux mihomo，由 workflow 负责 commit/push
用法：python refresh.py            （本机模式）
      python refresh.py --github   （Actions 模式，不 push，由 workflow commit）
输出：
  clash-verified.yaml   全量可用订阅（加密+明文，单一产物）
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

# ---------- 订阅源（顺序＝优先级，先占坑；实测可用率见 QUOTA 注释） ----------
# 2026-12-12 抽样实测（每源抽 70 个，gstatic 204，超时 5s）：
#   kooker 95.0% / snakem982 60.7% / ripaojiedian 27.8% / barabama 17.1%
#   nomorewalls 5.7% / mahdibland 2.9%  → 后两个与 rad_all/anaer 同属低质大源，配额压到 200
SOURCES = {
    # 2026-12-29 全地区补源（HK 优先，放最前保证 HK 保送优先占坑；本机 mihomo 逐条测活）：
    #   kris_res_hk=krisxu23 residential-by-country HK：10 节点 / 净增 8 / 本地 HK 存活 1
    #   redeyehare_hk=redeyehare output/by-country HK：68 节点 / 净增 14 / 51 hysteria2
    #   such757_hk=such757/freeip by-country HK：28 节点 / 净增 8
    #   hezhanlei_hk=hezhanleiok/freesub by-country HK：10 节点 / 净增 7
    #   mqgg_hk=mqgg5630-cyber/freesub by-country HK：39 节点 / 净增 3
    #   chenze_hk=chenzezho/freeISP-sub by-country HK：21 节点 / 净增 1
    #   sumber_hk=adiorany3/SumberYAML OpenClash HK：2 节点 / 净增 1
    "kris_res_hk": "https://raw.githubusercontent.com/krisxu23/FreeProxy-sub/main/output/residential-by-country/clash-HK.yaml",
    "redeyehare_hk": "https://raw.githubusercontent.com/redeyehare/free-vpn-subscriptions/main/output/by-country/clash-HK.yaml",
    "such757_hk":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-HK.yaml",
    "hezhanlei_hk": "https://raw.githubusercontent.com/hezhanleiok/freesub/main/output/by-country/clash-HK.yaml",
    "mqgg_hk":     "https://raw.githubusercontent.com/mqgg5630-cyber/freesub/main/output/by-country/clash-HK.yaml",
    "chenze_hk":   "https://raw.githubusercontent.com/chenzezho/freeISP-sub/main/output/by-country/clash-HK.yaml",
    "sumber_hk":   "https://raw.githubusercontent.com/adiorany3/SumberYAML/main/output/Country/OpenClash/HK.yaml",
    # 2026-12-31 HK 扩源（本机经 7898 实测拉取 + 与 clash-verified.yaml 2308 节点按 type/server/port/凭证去重）：
    #   xjins_hk=0xJins/x.sub trials_providers/HK.yaml：158 个 HK（全部带香港标记）/ 净增 154；
    #     本机 mihomo 测活 154 个里 0 存活（节点域名 gaierror，时点性死亡，留作每小时轮换候选）
    #   money_hk=moneyfly1/jichangnodes trials_providers/HK.yaml：78 个 HK / 净增 36 / 本机测活 0（TCP 超时）
    #   fansiphone_hk=fansiphone/pachong-tom snippets/nodes_HK.meta.yml：17 个 HK / 净增 17 / 本机测活 0
    #   txmiao_hk=txmiaomiaowu/openitr snippets/nodes_HK.yml：14 节点（10 个带 HK 标记）/ 净增 14 / 本机测活 0
    #   同日筛除：freeCM/AntoninusRothschild/Butterfiy810906/keke-eu/laoxinwu/w66361441/xiewan123/aaadddww/baidu169msn
    #     的 by-country/clash-HK.yaml 与现有源 100% 重合（净增 0~1）；SevBlog/petter-design/meroseem 净增 0~1；
    #     SoliSpirit/SolVPN ProxyList/Countries/Hong_Kong.txt（http/socks5 纯 IP:端口清单）本机测活 0/525；
    #     Diversan313/apex-parser、lorenzo 的 HK 文件 ≤8 节点；peasoft/NoMoreWalls snippets/nodes_HK 净增 0。
    "xjins_hk":    "https://raw.githubusercontent.com/0xJins/x.sub/main/trials_providers/HK.yaml",
    "money_hk":    "https://raw.githubusercontent.com/moneyfly1/jichangnodes/main/trials_providers/HK.yaml",
    "fansiphone_hk": "https://raw.githubusercontent.com/fansiphone/pachong-tom/main/snippets/nodes_HK.meta.yml",
    "txmiao_hk":   "https://raw.githubusercontent.com/txmiaomiaowu/openitr/main/snippets/nodes_HK.yml",
    "snakem982":   "https://raw.githubusercontent.com/snakem982/proxypool/main/source/clash-meta-2.yaml",
    "ripaojiedian":"https://raw.githubusercontent.com/ripaojiedian/freenode/main/clash",
    "au1rxx_all":  "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/all-verified/clash-0001.yaml",
    "zhuhaiuk":    "https://raw.githubusercontent.com/zhuhaiuk/free-nodes/main/clash_config.yaml",
    "datiya":      "https://free.datiya.com/uploads/20261210-clash.yaml",
    "xrayfree":    "https://www.xrayvip.com/free.yaml",
    "vxiaov":      "https://raw.githubusercontent.com/vxiaov/free_proxies/main/clash/clash.provider.yaml",
    "ermaozi":     "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/clash.yml",
    "free18":      "https://raw.githubusercontent.com/free18/v2ray/main/c.yaml",
    "au1rxx":      "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/clash.yaml",
    "barabama":    "https://raw.githubusercontent.com/Barabama/FreeNodes/main/nodes/clashmeta.yaml",
    "anaer":       "https://raw.githubusercontent.com/anaer/Sub/main/clash.yaml",
    "rad_all":     "https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main/all/clash.yaml",
    # 2026-12-12 20:35 新增：myfree=my-free-nodes（6h 更新，高质）；subspeed=sub-speedtest front.yaml（vless ws，带延迟名）
    "myfree":      "https://raw.githubusercontent.com/yugezhang27-bit/my-free-nodes/main/clash.yaml",
    "subspeed":    "https://raw.githubusercontent.com/evangrubb/sub-speedtest/main/front.yaml",
    # 2026-12-13 22:40 新增（本机实测取得到、非 404）：
    #   tssfly=ts-sf/fly 243KB/约 210 节点；autoproxy=Auto_proxy 长期订阅 167KB/base64 约 560 节点
    "tssfly":      "https://raw.githubusercontent.com/ts-sf/fly/main/clash",
    "autoproxy":   "https://raw.githubusercontent.com/w1770946466/Auto_proxy/main/Long_term_subscription_num",
    # 2026-12-20 21:05 新增（本机抽样实测：peasoft 350 节点/存活 18-30%/纯新增 85%，eternity 201 节点/存活 37%/纯新增 64%）
    "peasoft":     "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.meta.yml",
    "eternity":    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/Eternity.yml",
    # 2026-12-20 21:48 新增（本机实测：219 节点/11 条标新加坡，起临时 mihomo 逐条 ip-api 复验，5 条真出口 SG；
    #   现有 19 源里 119 条新加坡候选只有 4 条活/3.4%，新加坡池长期 0 —— 这个源是目前唯一稳定出 SG 的）
    "lemonnova":   "https://raw.githubusercontent.com/lemonnova/free-clash-nodes/main/clash.yaml",
    # 2026-12-25 新增（本机经 7898 实测 200 且非空）：
    #   pawdroid=Pawdroid/Free-servers base64 订阅；freefq=freefq/free base64 v2；
    #   ermaozi01=ermaozi01/free_clash_vpn clash yaml；passcro=zhangkaiitugithub/passcro speednodes
    "pawdroid":    "https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
    "freefq":      "https://raw.githubusercontent.com/freefq/free/master/v2",
    "ermaozi01":   "https://raw.githubusercontent.com/ermaozi01/free_clash_vpn/main/subscribe/clash.yml",
    "passcro":     "https://raw.githubusercontent.com/zhangkaiitugithub/passcro/main/speednodes.yaml",
    # 2026-12-25 新增（aiproxy A2 扩源收编：aiproxy 侧这两个单源与聚合重合率一直很低，
    # 收进聚合池统一测活后，aiproxy 1.1.14 可只留 GitHub精选 单源）：
    #   komeiji6=Komeiji6/Clash-config nodes 分支 proxies.yaml（实测约 61 节点）；
    #   oversizexl=oversizexl/FreeSubsCheck mihomo.yaml（实测约 76 节点）
    "komeiji6":    "https://raw.githubusercontent.com/Komeiji6/Clash-config/nodes/proxies.yaml",
    "oversizexl":  "https://raw.githubusercontent.com/oversizexl/FreeSubsCheck/main/mihomo.yaml",
    # 2026-12-26 新增（US 池补源：实例 US 存活长期贴告警线，聚合里 US 占比高的源不够。
    # 本机经 7898 实测 200：jostar 877 节点/US 名 315（每天自动聚合）；ches2010 602 节点/US 名 60
    # （每日更新）；kooker 54 节点（2026-12-12 抽样实测存活率 95%，量小质高））：
    "jostar":      "https://raw.githubusercontent.com/jostar1101/free-clash-sub/main/clash-merged-clean.yaml",
    "ches2010":    "https://raw.githubusercontent.com/ches2010/free-sub/main/clash.yaml",
    "kooker":      "https://raw.githubusercontent.com/kooker/FreeSubsCheck/main/mihomo.yaml",
    # 2026-12-26 新增（Muse 扩源实测拉取：与现有430去重净增 looomix+149/rekt0ro+95/
    # sunmiao+77/shaoyouvip+61/awesome-vpn+39/dongchengjie+1603；节点存活由本脚本测活过滤）：
    "looomix":     "https://raw.githubusercontent.com/looomix/Node-Configs/refs/heads/main/configs/clash/fast.yaml",
    "rekt0ro":     "https://raw.githubusercontent.com/rekt0ro/ProxyRift/main/subscriptions/light-clash.yaml",
    "sunmiao4458": "https://sunmiao4458.github.io/free-proxy-airport/clash.yaml",
    "shaoyouvip":  "https://raw.githubusercontent.com/shaoyouvip/free/refs/heads/main/all.yaml",
    "awesomevpn":  "https://raw.githubusercontent.com/awesome-vpn/awesome-vpn/master/clash.yaml",
    "dongchengjie":"https://raw.githubusercontent.com/dongchengjie/airport/refs/heads/main/subs/merged/tested_within.yaml",
    # 2026-12-26 四国扩源（US/CA/UK/AU 实拉：au1rxx 分国 US净增587/GB+300/CA+118/AU+16，
    # dabao 四国净增64，haiwanai 四国38；存活由本脚本测活过滤）：
    "au1rxx_us":   "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/by-country/clash-US.yaml",
    "au1rxx_gb":   "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/country/GB/clash-0001.yaml",
    "au1rxx_ca":   "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/country/CA/clash-0001.yaml",
    "au1rxx_au":   "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/country/AU/clash-0001.yaml",
    "dabao":       "https://raw.githubusercontent.com/DaBao-Lee/V2RayN-NodeShare/main/base64",
    "haiwanai":    "https://raw.githubusercontent.com/haiwanai/free-nodes/main/sub.yaml",
    # 2026-12-26 加急扩源（本机经 7898 实测 200 + 与 clash-verified.yaml 按名去重净增）：
    #   zixf=chenzhihan1751-cyber/node-sub-zixf base64：1460 节点 / US 名 84 / 净增 1046（US 净增 84）；
    #   elvisl8=elvisl8/sub-collector merged-clash.yaml：200 节点 / US 名 43 / 净增 200（US 净增 43）；
    #   v2raydog=v2raydog-node/free-nodes clash.yaml：11 节点 / US 2 / 净增 11；
    #   xyfqzy=xyfqzy/free-nodes base64：12 节点 / 净增 6（US 0）；
    #   zixf 量大 US 占比一般，配额压到 300；elvisl8 200 全收；小源各给 50。
    "zixf":        "https://raw.githubusercontent.com/chenzhihan1751-cyber/node-sub-zixf/main/sub/base64.txt",
    "elvisl8":     "https://raw.githubusercontent.com/elvisl8/sub-collector/main/out/merged-clash.yaml",
    "v2raydog":    "https://raw.githubusercontent.com/v2raydog-node/free-nodes/main/clash.yaml",
    "xyfqzy":      "https://raw.githubusercontent.com/xyfqzy/free-nodes/main/docs/subscriptions/base64.txt",
    # 2026-12-27 第二轮补 US 源（本机经 7898 实测拉取 + 本机 mihomo 测活）：
    #   cbusifabcap_meta=cbusifabcap/daily_free_vpn sub/ClashMeta.yml：3836 节点 / US 名 2638 /
    #   与现有聚合去重净增 2637（US 净增 1837）；本机测活 44 个真 US 出口存活（Los Angeles/San Jose），
    #   是这轮候选里唯一有本地 US 存活的源（其余 US 源本机测活 0 存活，未收）。
    "cbusifabcap_meta": "https://raw.githubusercontent.com/cbusifabcap/daily_free_vpn/main/sub/ClashMeta.yml",
    # 2026-12-27 第三轮补 US 源（本机 mihomo 测活，重点找含本地存活 US hysteria 的源）：
    #   ruk1ng=Ruk1ng001/freeSub clash.yaml：276 净增 / US 名 93 / US hysteria 33；本机 17 个 US 存活（8 个新端点）
    #   barabama_cfmem=Barabama/FreeNodes nodes/cfmem.yaml：30 净增 / US 名 22 / US hysteria 18；本机 17 个 US 存活（5 个新端点）
    #   ssrsub=ssrsub/ssr clash.yaml：236 净增 / US 名 63 / US hysteria 15；本机 3 个 US 存活（2 个新端点）
    #   sakha_clash=sakha1370/OpenRay output/converted/all_valid_proxies_clash_config.yaml：
    #     4818 净增 / US 名 1069 / US hysteria 24；本机 8 个 US 存活（6 个新端点）
    #   chengaopan_us=chengaopan/AutoMergePublicNodes snippets/nodes_US.meta.yml：
    #     101 净增 / US 名 24 / US hysteria 12；本机 11 个 US 存活（当前与已有源重合，留作轮换）
    "ruk1ng":      "https://raw.githubusercontent.com/Ruk1ng001/freeSub/main/clash.yaml",
    "barabama_cfmem": "https://raw.githubusercontent.com/Barabama/FreeNodes/main/nodes/cfmem.yaml",
    "ssrsub":      "https://raw.githubusercontent.com/ssrsub/ssr/master/clash.yaml",
    "sakha_clash": "https://raw.githubusercontent.com/sakha1370/OpenRay/main/output/converted/all_valid_proxies_clash_config.yaml",
    "chengaopan_us": "https://raw.githubusercontent.com/chengaopan/AutoMergePublicNodes/master/snippets/nodes_US.meta.yml",
    # 2026-12-27 全池补源（不只 US：本机经 7898 实测拉取 + 与当前 935 节点按 type/server/port/凭证去重净增）：
    #   krisxu23=FreeProxy-sub output/clash.yaml：1172 节点 / 净增 990 / US 名 618（净增 457）
    #   guhaoxin=dsh-vpn clash.yaml：2492 节点 / 净增 2108 / US 名 1183（净增 891）
    #   mingzzzz=clash-subscriptions clash-mi-all.yaml：962 节点 / 净增 798 / US 名 684（净增 520）
    #   farshid78=Free-v2ray-Configs verified/clash.yaml：2296 节点 / 净增 1758 / US 名 1121（净增 882）
    #   hulibuld=free-nodes-daily output/full_clash.yaml：300 节点 / 净增 118 / US 名 205（净增 81）
    #   wangzihao_eu=free-europe-nodes clash.yaml：80 节点 / 去重 40 / 净增 31（欧洲源，补欧区多样性）
    #   kaneki=free-nodes-sub sub.yaml：87 节点 / 净增 84 / US 名 13
    #   bors6656=free-vpn-sub dist/clash.yaml：150 节点 / 净增 77 / US 名 64（净增 27）
    #   kzeng=free-proxy-airport docs/clash.yaml：63 节点 / 净增 62 / US 名 3
    #   jessie_pool=node-pool dist/clash.yaml：31 节点 / 净增 19 / US 名 24（净增 13）
    "krisxu23":    "https://raw.githubusercontent.com/krisxu23/FreeProxy-sub/main/output/clash.yaml",
    "guhaoxin":    "https://raw.githubusercontent.com/guhaoxin123/dsh-vpn/main/clash.yaml",
    "mingzzzz":    "https://raw.githubusercontent.com/mingzzzz-qq/clash-subscriptions/main/clash-mi-all.yaml",
    "farshid78":   "https://raw.githubusercontent.com/farshid78/Free-v2ray-Configs/main/verified/clash.yaml",
    "hulibuld":    "https://raw.githubusercontent.com/hulibuld/free-nodes-daily/main/output/full_clash.yaml",
    "wangzihao_eu": "https://raw.githubusercontent.com/wangzihaonick/free-europe-nodes/main/clash.yaml",
    "kaneki":      "https://raw.githubusercontent.com/kaneki649717/free-nodes-sub/main/sub.yaml",
    "bors6656":    "https://raw.githubusercontent.com/Bors6656/free-vpn-sub/master/dist/clash.yaml",
    "kzeng":       "https://raw.githubusercontent.com/kzeng/free-proxy-airport/main/docs/clash.yaml",
    "jessie_pool": "https://raw.githubusercontent.com/Jessie-guan/node-pool/main/dist/clash.yaml",
    # 2026-12-28 全池补源（HK/TW 优先，再 JP/SG/DE/GB/CA/NL/FR/KR/AU；本机经 7898 实测拉取 +
    # 本机 mihomo 逐条测活，括号内为本地存活数）：
    #   au_hk_c=Au1rxx output/country/HK/clash-0001.yaml：405 节点 / 净增 14 / 本地 HK 存活 4（95~1980ms）
    #   au_tw_c=Au1rxx output/country/TW/clash-0001.yaml：70 节点 / 净增 9 / 本地 TW 存活 1（122ms）
    #   vpntop=ClashX-V2Ray-TopFreeProxy combine/clash.config.yaml：3018 节点 / 净增 2882 / 本地 HK 存活 2
    #   metafetch=lanzm/MetaFetch list.meta.yml：2296 节点 / 净增 1560 / 本地 HK 存活 1
    #   sharedaily=share-daily/node clash.yaml：892 节点 / 净增 365 / 本地 HK 存活 1
    #   freeharbor=Leechuihui/FreeHarbor clients/clash.yaml：1284 节点 / 净增 1197 / 本地 HK 存活 1
    #   nilvox=nilvox/node-subscription dist/all.yaml：11399 节点 / 净增 9204 / 本地 HK 1、TW 1
    #   freehub=liuweicool77-maker/free-node-hub dist/free-proxies.yaml：400 节点 / 净增 287 / HK 7 TW 5 JP 21 SG 58 KR 14 AU 285
    #   crawler=Berlinye555/vpn-node-crawler output/clash.yaml：600 节点 / 净增 513 / DE 78 GB 61 CA 38 NL 60 FR 61
    #   zhiweide=zhiweide/clash-nodes clash.yaml：5346 节点 / 净增 1828 / TW 55 JP 248 SG 392
    #   awwy1222=awwy1222/node-checker-sub sub.yaml：71 节点 / 净增 53 / DE 13 NL 4 FR 7 JP 3
    "au_hk_c":     "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/country/HK/clash-0001.yaml",
    "au_tw_c":     "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/country/TW/clash-0001.yaml",
    "vpntop":      "https://raw.githubusercontent.com/VPN-Subcription-Links/ClashX-V2Ray-TopFreeProxy/main/combine/clash.config.yaml",
    "metafetch":   "https://raw.githubusercontent.com/lanzm/MetaFetch/master/list.meta.yml",
    "sharedaily":  "https://raw.githubusercontent.com/share-daily/node/main/clash.yaml",
    "freeharbor":  "https://raw.githubusercontent.com/Leechuihui/FreeHarbor/main/clients/clash.yaml",
    "nilvox":      "https://raw.githubusercontent.com/nilvox/node-subscription/main/dist/all.yaml",
    "freehub":     "https://raw.githubusercontent.com/liuweicool77-maker/free-node-hub/main/dist/free-proxies.yaml",
    "crawler":     "https://raw.githubusercontent.com/Berlinye555/vpn-node-crawler/main/output/clash.yaml",
    "zhiweide":    "https://raw.githubusercontent.com/zhiweide/clash-nodes/main/clash.yaml",
    "awwy1222":    "https://raw.githubusercontent.com/awwy1222/node-checker-sub/main/sub.yaml",
    # 2026-12-28 二轮补源（HK/TW 优先 + 全池；本机经 7898 实测拉取 + mihomo 逐条测活）：
    #   clashnodefree=clashnodefree.com/sub/clash.yml：4222 节点 / US 1362 GB 214 DE 210 SG 188 NL 131 JP 118 HK 117 TW 50
    #   leidahub=leidahub.top/clash.yaml：500 节点 / US 348 JP 52 SG 51 HK 25
    #   sun9426=sun9426.github.io subscribe/Clash.yaml：449 节点 / US 362 HK 34 JP 26
    #   psu_hk=passionsu-su/free-nodes region/clash/hk.yaml：5 节点 / 本地 HK 存活 1（867ms）
    #   au_hk_byc=Au1rxx output/by-country/clash-HK.yaml：64 节点（源标签 HK）
    #   au_tw_byc=Au1rxx output/by-country/clash-TW.yaml：8 节点（源标签 TW）
    #   clashfree=clashfree.cc/sub/clash.yaml：60 节点 / SG 25 DE 22 HK 4 JP 4
    #   kris_hk=krisxu23 output/by-country/clash-HK.yaml：2 节点
    #   kris_tw_byc=krisxu23 output/by-country/clash-TW.yaml：1 节点
    "clashnodefree": "https://clashnodefree.com/sub/clash.yml",
    "leidahub":    "https://leidahub.top/clash.yaml",
    "sun9426":     "https://raw.githubusercontent.com/sun9426/sun9426.github.io/main/subscribe/Clash.yaml",
    "psu_hk":      "https://raw.githubusercontent.com/passionsu-su/free-nodes/main/region/clash/hk.yaml",
    "au_hk_byc":   "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/by-country/clash-HK.yaml",
    "au_tw_byc":   "https://raw.githubusercontent.com/Au1rxx/free-vpn-subscriptions/main/output/by-country/clash-TW.yaml",
    "clashfree":   "https://clashfree.cc/sub/clash.yaml",
    "kris_hk":     "https://raw.githubusercontent.com/krisxu23/FreeProxy-sub/main/output/by-country/clash-HK.yaml",
    "kris_tw_byc": "https://raw.githubusercontent.com/krisxu23/FreeProxy-sub/main/output/by-country/clash-TW.yaml",
    # 2026-12-29 全地区补源（按国家分文件 + 通用大源；本机 mihomo 逐条测活）：
    #   such757_*=such757/freeip output/by-country：TW 12 / JP 84 / SG 169 / DE 109 / GB 67 /
    #     KR 29 / FR 63 / NL 110 / CA 72 / AU 10 / IN 8 节点；本地存活 SG/DE/GB/FR 各 1
    #   snapdragon_extra=SnapdragonLee/SystemProxy dist/clash_config_extra.yaml：724 节点 /
    #     净增 633 / GB 118 CA 45 SG 39 DE 34 JP 14 NL 13 HK 5 AU 3 IN 1 US 221；本地存活 14
    #   wzm_freesub=wzmwayne/proxy-node output/freesub/clash.yaml：506 节点 / 净增 467 /
    #     US 199 DE 49 NL 26 SG 25 JP 15 FR 9 GB 7；本地存活 175（其中加密 8）
    #   wzm_yoyapai=wzmwayne/proxy-node output/yoyapai/clash.yaml：370 节点 / 净增 346 /
    #     US 39 DE 26 CA 26 HK 18 FR 14 JP 9 NL 8 GB 6 KR 4 SG 4；本地存活 2
    #   wzm_nodetoolbox=wzmwayne/proxy-node output/nodetoolbox/clash.yaml：63 节点 / 净增 35 /
    #     US 33 DE 7 NL 3 GB 2；本地存活 5
    #   mfuu_sub=mfuu/FreeProxies sub.yaml：166 节点 / 净增 158 / DE 10 GB 4 KR 2 SG 2；本地存活 1
    #   latifangren_all=latifangren/mihomo-pools providers/ALL.yaml：587 节点 / 净增 572 /
    #     vless 544 trojan 43；本地存活 7
    "such757_tw":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-TW.yaml",
    "such757_jp":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-JP.yaml",
    "such757_sg":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-SG.yaml",
    "such757_de":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-DE.yaml",
    "such757_gb":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-GB.yaml",
    "such757_kr":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-KR.yaml",
    "such757_fr":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-FR.yaml",
    "such757_nl":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-NL.yaml",
    "such757_ca":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-CA.yaml",
    "such757_au":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-AU.yaml",
    "such757_in":  "https://raw.githubusercontent.com/such757/freeip/main/output/by-country/clash-IN.yaml",
    "snapdragon_extra": "https://raw.githubusercontent.com/SnapdragonLee/SystemProxy/master/dist/clash_config_extra.yaml",
    "wzm_freesub": "https://raw.githubusercontent.com/wzmwayne/proxy-node/main/output/freesub/clash.yaml",
    "wzm_yoyapai": "https://raw.githubusercontent.com/wzmwayne/proxy-node/main/output/yoyapai/clash.yaml",
    "wzm_nodetoolbox": "https://raw.githubusercontent.com/wzmwayne/proxy-node/main/output/nodetoolbox/clash.yaml",
    "mfuu_sub":    "https://raw.githubusercontent.com/mfuu/FreeProxies/master/sub.yaml",
    "latifangren_all": "https://raw.githubusercontent.com/latifangren/mihomo-pools/gh-pages/providers/ALL.yaml",
    # 2026-12-29 再扩源（本机经 7898 实测 200 + 与现有 105 源按 type/server/port/凭证去重净增；
    #   括号内为并入本批前序源后的顺序净增；本批 7 源合计顺序净增 567：
    #   US 254 / HK 29 / TW 4 / JP 10 / SG 11 / KR 17 / DE 34 / GB 21 / NL 15 / FR 14 / CA 9 / IN 8 / AU 2 / 未标 139；
    #   同批候选里的 by-country 克隆仓（meroseem/butterfiy/laoxinwu 等 13 个）与现有源 100% 重合（13 仓合计仅净增 57），
    #   SumberYAML 其余国家文件为 2026-06/07 陈旧文件（净增 1~8），zzxlove8/1 净增 2994 但 2853 个是 http/socks5，均未收）：
    #   itxve_nodeshare=itxve/fetch-clash-node node/NodeShare.yaml：279 节点 / 净增 271 /
    #     US 193 HK 7 JP 8 DE 8 KR 8 GB 6 NL 6 FR 5 IN 5 SG 3 TW 1 CA 1 AU 1
    #   itxve_clashnode=itxve/fetch-clash-node node/ClashNode.yaml：89 节点 / 净增 89 /
    #     未标 31 US 23 DE 16 HK 11 KR 2 NL 2 JP 2 FR 1 SG 1
    #   itxve_merge=itxve/fetch-clash-node node/merge.yaml：78 节点 / 与现有源去重净增 70 /
    #     并入前两个 itxve 源后顺序净增 14（KR 6 未标 5 US 1 NL 1 HK 1）
    #   zyqqai_subout=zyqqai/subs subscribe/output/free-clash.yaml：212 节点 / 净增 63 /
    #     未标 31 DE 7 SG 6 NL 4 FR 4 US 3 HK 2 GB 2 CA 2 AU 1 TW 1
    #   xifan001=xifan001-lab/clash-sub clash.yaml：150 节点 / 净增 62 /
    #     未标 29 US 12 GB 8 IN 3 FR 3 HK 2 DE 2 TW 1 KR 1 NL 1（含 http 80 / socks5 35）
    #   shifeiquan=shifeiquan520/shifeiquan3 output/clash.yaml：200 节点 / 净增 59 /
    #     US 22 未标 22 CA 5 GB 4 HK 4 NL 1 FR 1
    #   nostalume_merged=nostalume/FreeNodes nodes/merged.yaml：352 节点 / 净增 9 /
    #     HK 2 未标 2 SG 1 TW 1 CA 1 GB 1 DE 1
    "itxve_nodeshare": "https://raw.githubusercontent.com/itxve/fetch-clash-node/main/node/NodeShare.yaml",
    "itxve_clashnode": "https://raw.githubusercontent.com/itxve/fetch-clash-node/main/node/ClashNode.yaml",
    "itxve_merge": "https://raw.githubusercontent.com/itxve/fetch-clash-node/main/node/merge.yaml",
    "zyqqai_subout": "https://raw.githubusercontent.com/zyqqai/subs/main/subscribe/output/free-clash.yaml",
    "xifan001":    "https://raw.githubusercontent.com/xifan001-lab/clash-sub/main/clash.yaml",
    "shifeiquan":  "https://raw.githubusercontent.com/shifeiquan520/shifeiquan3/main/output/clash.yaml",
    "nostalume_merged": "https://raw.githubusercontent.com/nostalume/FreeNodes/main/nodes/merged.yaml",
    # 2026-12-30 再扩源（本机经 7898 实测 200 + 与现有 112 源 25011 个去重键按 type/server/port/凭证去重）：
    #   maker1305=1305156874-maker/clash-sub clash.yaml：3592 节点 / 净增 567 / 全在文件前 4000 内
    #     US 48 FR 131 DE 49 NL 30 GB 14 HK 7 SG 5 CA 2 JP 2 KR 2 AU 1 未标 276；
    #     vless 362 vmess 152 ss 44 trojan 9（无 http/socks5）；本机 mihomo 测活净增 0/567（供轮换候选）。
    #   同日筛除：zhangph7/clash-sub（12614 节点聚合镜像，前 4000 内净增仅 55，其余净增在 4000 之后，
    #     且本机存活的 8 个净增节点全是 http 类型被 aiproxy exclude_types 过滤，未收）；
    #     amirhosseinawaw/zargari-sub（净增 130，本机存活 0/130）；Huibq/TrojanLinks links/temporary
    #     （净增 137 全 vmess，本机存活 0/137）；yuluo688/clash-hot-countries（净增 24，http/socks5 为主）；
    #     m1305 以外的 fresh 仓多为已收源镜像或 README 导流站（净增 0~24）。
    "maker1305":   "https://raw.githubusercontent.com/1305156874-maker/clash-sub/main/clash.yaml",
    # 2026-12-30 手机扩源（面向 HK/TW/JP/SG 低延迟）：zzxlove8/1 已优化.yaml（4944 节点 / clean 3442）：
    #   与现有 113 源 25516 键去重净增 2994，其中 HK 99 + TW 19 共 118 个净增（HK/TW 豁免配额与 4000 索引上限，
    #   全部入桶）；本机 mihomo 测活这 118 个里 4 个存活（HK 3 http/tls 370~610ms、TW 1 http/tls 1614ms）。
    #   其余净增多为 http/socks5 明文（2853 个），配额压到 50 只留少量轮换候选，避免明文污染主订阅。
    #   同日试过的地区专用源（redeyehare JP/SG/TW、hezhanleiok JP/SG、chengaopan JP、peasoft JP、
    #   Au1rxx/krisxu23/such757 各国文件）去重净增 0~156，但本机测活 0/245（8s 超时），未收。
    "zzxlove8":    "https://raw.githubusercontent.com/zzxlove8/1/main/%E5%B7%B2%E4%BC%98%E5%8C%96.yaml",
}
# 单源入池配额：高质小源不设限，低质大源截断，避免挤掉后面的好源
QUOTA = {
    "barabama": 300, "anaer": 300, "rad_all": 300, "au1rxx": 250, "ermaozi": 250,
    "free18": 150, "myfree": 200, "subspeed": 150, "tssfly": 200, "autoproxy": 250,
    "peasoft": 320, "eternity": 200, "lemonnova": 240,
    "pawdroid": 100, "freefq": 100, "ermaozi01": 200, "passcro": 200,
    "komeiji6": 100, "oversizexl": 150,
    "jostar": 400, "ches2010": 300, "kooker": 150,
    "looomix": 200, "rekt0ro": 120, "sunmiao4458": 120, "shaoyouvip": 100,
    "awesomevpn": 80, "dongchengjie": 300,
    "au1rxx_us": 300, "au1rxx_gb": 250, "au1rxx_ca": 150, "au1rxx_au": 60,
    "dabao": 150, "haiwanai": 100,
    "zixf": 300, "elvisl8": 200, "v2raydog": 50, "xyfqzy": 50,
    "cbusifabcap_meta": 1000,
    "ruk1ng": 400, "barabama_cfmem": 100, "ssrsub": 300, "sakha_clash": 600, "chengaopan_us": 150,
    "krisxu23": 300, "guhaoxin": 300, "mingzzzz": 250, "farshid78": 300,
    "hulibuld": 200, "wangzihao_eu": 80, "kaneki": 80, "bors6656": 100,
    "kzeng": 60, "jessie_pool": 31,
    "au_hk_c": 200, "au_tw_c": 100, "vpntop": 300, "metafetch": 300,
    "sharedaily": 300, "freeharbor": 100, "nilvox": 400, "freehub": 250,
    "crawler": 300, "zhiweide": 300, "awwy1222": 71,
    "clashnodefree": 500, "leidahub": 300, "sun9426": 300, "psu_hk": 50,
    "au_hk_byc": 100, "au_tw_byc": 50, "clashfree": 100, "kris_hk": 50, "kris_tw_byc": 50,
    "kris_res_hk": 50, "redeyehare_hk": 100, "such757_hk": 50, "hezhanlei_hk": 50,
    "mqgg_hk": 50, "chenze_hk": 50, "sumber_hk": 20,
    "xjins_hk": 200, "money_hk": 120, "fansiphone_hk": 50, "txmiao_hk": 50,
    "such757_tw": 50, "such757_jp": 120, "such757_sg": 200, "such757_de": 150,
    "such757_gb": 100, "such757_kr": 50, "such757_fr": 100, "such757_nl": 150,
    "such757_ca": 100, "such757_au": 30, "such757_in": 30,
    "snapdragon_extra": 800, "wzm_freesub": 550, "wzm_yoyapai": 400,
    "wzm_nodetoolbox": 80, "mfuu_sub": 200, "latifangren_all": 600,
    "itxve_nodeshare": 300, "itxve_clashnode": 100, "itxve_merge": 80,
    "zyqqai_subout": 250, "xifan001": 160, "shifeiquan": 220, "nostalume_merged": 200,
    "maker1305": 600, "zzxlove8": 50,
}
DEFAULT_QUOTA = 400
# 已停用源（2026-12-31 体检：保留在 SOURCES 里留档，不再抓取/占配额）。
# 判据：manifest 本轮 kept=0 + source-history 连续 >=10 轮复验存活为 0 + 实测抓取
# 返回 0 个可解析节点（pawdroid/xyfqzy 返回 200 但解析不出节点，kris_tw_byc 已 404）。
DISABLED_SOURCES = {
    "pawdroid", "passcro", "kooker", "dabao", "haiwanai", "v2raydog", "xyfqzy",
    "wangzihao_eu", "freehub", "au_hk_byc", "au_tw_byc", "kris_hk", "kris_tw_byc",
    "such757_tw", "such757_au", "such757_in", "wzm_nodetoolbox",
}
MIRRORS = ["", "https://hk.gh-proxy.com/", "https://gh-proxy.com/"]
# clean() 的类型白名单：mihomo 支持但字段复杂的生僻协议不收，防止单颗畸形节点测死全池
SAFE_TYPES = {"ss", "ssr", "vmess", "vless", "trojan", "hysteria", "hysteria2",
              "tuic", "snell", "anytls", "http", "socks5"}
# US 节点名识别：US 优先取样与复验保送共用（只认地区标记，不认裸 "us" 子串，避免误伤 Russia 等）
US_NAME_RE = re.compile(
    r"🇺🇸|美国|美國|united states|\bUSA?\b|(?<![A-Za-z])US[-_ ]?\d|"
    r"洛杉矶|圣何塞|纽约|西雅图|达拉斯|芝加哥|迈阿密|硅谷|凤凰城|亚特兰大|波特兰|拉斯维加斯|华盛顿|休斯顿|丹佛|波士顿|弗吉尼亚|俄亥俄|俄勒冈|加州|得州|德州|"
    r"los angeles|san jose|new york|seattle|dallas|chicago|miami|silicon valley|phoenix|atlanta|portland|las vegas|washington|houston|denver|boston|virginia|ohio|oregon|california|texas",
    re.I)


def is_us_name(name):
    return bool(US_NAME_RE.search(str(name or "")))

# HK/TW 节点名识别：地区预留、配额豁免与保送共用
HKTW_NAME_RE = re.compile(r"🇭🇰|香港|Hong\s*Kong|\bHK\b|🇹🇼|台湾|台灣|Taiwan|Taipei|\bTW\b", re.I)
# 地区专用源标签（au_hk_c / au_tw_c / kris_hk / psu_hk ...）的节点名常常不带地区标记
# （vless-1943482601 之类），按源标签补地区，否则这些源整源都进不了地区预留与保送。
SRC_REGION_TOKENS = {"hk": "HK", "tw": "TW", "jp": "JP", "sg": "SG", "kr": "KR",
                     "de": "DE", "fr": "FR", "gb": "GB", "ca": "CA", "nl": "NL",
                     "au": "AU", "in": "IN"}
# 每个源最多额外保留的 HK/TW 节点数（不受 QUOTA 截断，2026-12-28 加）
HK_TW_CAP = 250
# 地区保送进产物的地区/正则/上限（2026-12-29 从 HK/TW 扩到全部地区）：
# Actions runner 在海外，很多节点只对大陆网络开放；保送节点由 aiproxy 本机测活筛选。
# HK 提到 500（原 200 会截掉 sakha_clash 之后源里的 HK 节点，实测被截的 188 个里 9 个本机存活）。
# 2026-12-30 手机扩源：HK 500→650（容纳 zzxlove8 新增 99 个 HK 净增），JP/SG 60→300（源桶里
#   JP 229 / SG 169 个候选原被 60 上限截掉 338 个，本机实测被截的里 5 个存活：JP 4 SG 1）。
# 2026-12-31 HK 扩源：HK 650→900 / HK_TW_CAP 200→250 —— 本机复核实测：当前 114 源去重后 HK 候选
#   697 个，650 上限在 clashnodefree 之后就把 sun9426/psu_hk/itxve/xifan001/shifeiquan 的 HK 截掉
#   了（xifan001 有本机存活 HK）；本轮再加 xjins_hk/money_hk/fansiphone_hk/txmiao_hk 净增 ~220 个，
#   HK 候选约 920，上限同步提到 900 让 HK 不再被保送上限挤掉（US 走 US 优先取样 + 保送，不受影响）。
REGION_EXTRA_PATS = (
    ("HK", r"🇭🇰|香港|Hong\s*Kong|\bHK\b", 900),
    ("TW", r"🇹🇼|台湾|台灣|Taiwan|Taipei|\bTW\b", 200),
    ("JP", r"🇯🇵|日本|Japan|\bJP\b", 300),
    ("SG", r"🇸🇬|新加坡|Singapore|\bSG\b", 300),
    ("KR", r"🇰🇷|韩国|韓國|Korea|\bKR\b", 60),
    ("DE", r"🇩🇪|德国|德國|Germany|\bDE\b", 60),
    ("GB", r"🇬🇧|英国|英國|United Kingdom|\bGB\b|\bUK\b", 60),
    ("NL", r"🇳🇱|荷兰|荷蘭|Netherlands|\bNL\b", 60),
    ("FR", r"🇫🇷|法国|法國|France|\bFR\b", 60),
    ("CA", r"🇨🇦|加拿大|Canada|\bCA\b", 60),
    ("AU", r"🇦🇺|澳大利亚|澳洲|Australia|\bAU\b", 60),
    ("IN", r"🇮🇳|印度|India|\bIN\b", 60),
)


def src_region(src):
    hits = [SRC_REGION_TOKENS[t] for t in re.split(r"[_-]", str(src or "").lower())
            if t in SRC_REGION_TOKENS]
    return hits[-1] if hits else None

# ---------- 单源健康度（A2）：每源存活率历史 + 连续 0 存活自动降权 ----------
# 每轮刷新把「每源 去重保留/复验存活/存活率」追加进 source-history.json（随仓库提交，
# 跨轮累计）；连续 ZERO_DEMOTE 轮复验存活为 0 的源自动降权：配额压到 DEMOTE_QUOTA、
# 排到去重与轮询取样的最末位。任一轮重新测出存活节点即复位。
HEALTH_FILE = "source-history.json"
SOURCE_HEALTH_FILE = "source-health.json"
ZERO_DEMOTE = 3
DEMOTE_QUOTA = 50
HISTORY_KEEP = 12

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


class _DupKeyError(ValueError):
    """同一 YAML 映射里出现重复键。PyYAML 默认后者覆盖前者，会悄悄吃掉坏文件，mihomo 则会直接加载失败。"""


class _StrictLoader(yaml.SafeLoader):
    pass


def _strict_mapping(loader, node, deep=False):
    seen = set()
    for k, _v in node.value:
        key = loader.construct_object(k, deep=deep)
        if key in seen:
            raise _DupKeyError(f"YAML 重复键 {key!r}（第 {k.start_mark.line + 1} 行）")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _strict_mapping)


def find_dup_keys(path):
    """检查 YAML 文件有无重复键/解析错误：没问题返回 None，有问题返回错误描述。"""
    try:
        with open(path, encoding="utf-8") as f:
            yaml.load(f, Loader=_StrictLoader)
        return None
    except _DupKeyError as e:
        return str(e)
    except Exception as e:  # 语法错误等
        return f"{type(e).__name__}: {e}"


def load_health():
    """读取每源健康度历史（文件缺失/损坏按空历史起算，不影响本轮刷新）。"""
    try:
        with open(os.path.join(REPO, HEALTH_FILE), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("sources", {}) if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_health(health):
    with open(os.path.join(REPO, HEALTH_FILE), "w", encoding="utf-8") as f:
        json.dump({"updated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sources": health},
                  f, ensure_ascii=False, indent=2)


def effective_quota(k, demoted):
    return DEMOTE_QUOTA if k in demoted else QUOTA.get(k, DEFAULT_QUOTA)


def ordered_sources(demoted):
    """去重与轮询取样的源顺序：健康源按原优先级在前，降权源排最末（先占坑让位）。"""
    ks = list(SOURCES)
    return [k for k in ks if k not in demoted] + [k for k in ks if k in demoted]


def update_health(health, kept, verified_by_src):
    """每轮结束更新每源健康度，返回本轮新降权的源名单。

    判据是「复验存活数」而不是抓取数：抓得到但全军覆没、或整轮抓取失败，
    都计一轮 0 存活；连续 ZERO_DEMOTE 轮 0 存活标记降权，测出存活即复位。
    """
    demoted_now = []
    for k in SOURCES:
        if k in DISABLED_SOURCES:
            continue
        h = health.setdefault(k, {"recent": [], "zero_streak": 0, "demoted": False})
        kp, v = kept.get(k, 0), verified_by_src.get(k, 0)
        h["recent"].append({"date": time.strftime("%Y-%m-%d %H:%M"),
                            "kept": kp, "verified": v,
                            "rate": round(v / kp * 100, 1) if kp else 0.0})
        del h["recent"][:-HISTORY_KEEP]
        if v > 0:
            if h.get("demoted"):
                h["demoted"] = False
                print(f"  ♻️ {k} 重新测出 {v} 个复验存活节点，解除降权")
            h["zero_streak"] = 0
        else:
            h["zero_streak"] = h.get("zero_streak", 0) + 1
            if h["zero_streak"] >= ZERO_DEMOTE and not h.get("demoted"):
                h["demoted"] = True
                demoted_now.append(k)
    return demoted_now


def fetch_stats(url, tries=3):
    """抓取单个源，返回 (bytes|None, 统计信息)。统计信息供 source-health.json 使用。"""
    t0 = time.time()
    status, size, err = 0, 0, ""
    for attempt in range(tries):
        for m in MIRRORS:
            u = m + url if m else url
            try:
                req = urllib.request.Request(u, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=40, context=ctx) as r:
                    d = r.read()
                    status = getattr(r, "status", 200) or 200
                size = len(d)
                if len(d) > 500:
                    return d, {"status": status, "bytes": size,
                               "secs": round(time.time() - t0, 2), "error": ""}
                err = f"too small ({len(d)} bytes)"
            except urllib.error.HTTPError as e:
                status, err = e.code, f"HTTP {e.code}"
            except Exception as e:
                status, err = 0, f"{type(e).__name__}: {str(e)[:80]}"
            continue
        time.sleep(2)
    return None, {"status": status, "bytes": size, "secs": round(time.time() - t0, 2),
                  "error": err}


def fetch(url, tries=3):
    return fetch_stats(url, tries)[0]


def save_source_health(fetch_info, node_counts):
    """每轮刷新落盘 source-health.json（替代已停更的 sg-source-health 外部脚本）。"""
    rows = []
    for k in SOURCES:
        if k in DISABLED_SOURCES:
            continue
        info = fetch_info.get(k, {})
        rows.append({"name": k, "status": info.get("status", 0),
                     "bytes": info.get("bytes", 0), "secs": info.get("secs", 0),
                     "nodes": node_counts.get(k, 0),
                     **({"error": info["error"]} if info.get("error") else {})})
    ok = sum(1 for r in rows if r["status"] == 200)
    doc = {"time": time.strftime("%a %b %d %H:%M:%S %Y"),
           "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "total": len(rows), "ok": ok, "bad": len(rows) - ok,
           "disabled": sorted(DISABLED_SOURCES),
           "sources": rows}
    with open(os.path.join(REPO, SOURCE_HEALTH_FILE), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"  🩺 source-health.json：{ok}/{len(rows)} 源 HTTP 200，失败 {len(rows) - ok}，"
          f"已停用 {len(DISABLED_SOURCES)}")
    return doc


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
    # 布尔字段规范化：部分源把 true/false 写成字符串，mihomo 按 bool 解析会 fatal
    for bk in ("tls", "udp", "xudp", "udp-relay", "skip-cert-verify", "allowInsecure", "remote-resolve"):
        if bk in p and p[bk] is not None:
            v = p[bk]
            p[bk] = v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes", "on")
    t = str(p.get("type", "") or "").lower()
    # 类型白名单：wireguard/mieru/ssh 这类复杂协议字段五花八门，一颗畸形节点会把整个
    # 内核测试拖死（2026-12-26 连续两轮 fatal：unset fields down/up、illegal base64），
    # 生僻类型直接不收；主流协议做必填字段检查，缺关键凭据的节点必死不占测试名额。
    if t not in SAFE_TYPES:
        return None
    def _need(key):
        return bool(str(p.get(key, "") or "").strip())
    if t in ("vmess", "vless", "tuic") and not _need("uuid"):
        return None
    if t in ("trojan", "anytls") and not _need("password"):
        return None
    if t == "ss" and not (_need("cipher") and _need("password")):
        return None
    if t == "ssr" and not all(_need(k) for k in ("cipher", "password", "protocol", "obfs")):
        return None
    if t == "snell" and not _need("psk"):
        return None
    if t == "hysteria2" and not _need("password"):
        return None
    if p.get("type") == "vless" and not p.get("flow"):
        p.pop("flow", None)
    # vmess 空 cipher 会让内核启动 fatal（Parse config error: vmess: unsupported security type: ，
    # 2026-12-29 itxve_merge / nilvox 源触发）；缺省按客户端惯例补 auto
    if t == "vmess" and not _need("cipher"):
        p["cipher"] = "auto"
    # ws-opts.headers 里空值/非字符串会让内核启动 fatal（filed ws-opts.headers[Host] invalid，
    # 2026-12-28 metafetch/nilvox 源触发，mihomo -t 预检拦不住）；空值直接删掉该 header
    wo = p.get("ws-opts")
    if isinstance(wo, dict):
        h = wo.get("headers")
        if isinstance(h, dict):
            for hk in list(h):
                hv = h[hk]
                if not isinstance(hv, str) or not hv.strip():
                    h.pop(hk, None)
            if not h:
                wo.pop("headers", None)
    # hysteria(v1) 的 up/down 是必填整数带宽：缺/空/非数字都会让内核起不来；
    # auth 字段 mihomo 按 base64 解码，明文口令必须挪到 auth-str（实测 ches2010 源
    # 「dongtaiwang.com」明文放 auth → illegal base64 fatal）
    if t == "hysteria":
        for src, dst in (("up-mbps", "up"), ("down-mbps", "down")):
            if src in p and dst not in p:
                try:
                    p[dst] = int(p.pop(src))
                except Exception:
                    p.pop(src, None)
        if "auth" in p:
            a = str(p.get("auth", "") or "").strip()
            try:
                base64.b64decode(a, validate=True)
            except Exception:
                p["auth-str"] = a
            p.pop("auth", None)
        try:
            if int(p.get("up", 0)) <= 0 or int(p.get("down", 0)) <= 0:
                return None
        except Exception:
            return None
        if not _need("auth-str"):
            return None
    else:
        # 空字符串的 down/up 会让 mihomo 启动 fatal（proxy N: '' has unset fields: down, up）
        for ik in ("down", "up"):
            if ik in p:
                try:
                    p[ik] = int(p[ik])
                except Exception:
                    p.pop(ik, None)
    # hysteria/hysteria2 缺 up/down 同样 fatal（2026-12-26 新源触发，内核没起来整轮白跑）：
    # 给默认带宽保住节点；空名字补名，避免 '' 节点
    if t in ("hysteria", "hysteria2"):
        p.setdefault("up", 50)
        p.setdefault("down", 100)
    if not str(p.get("name", "") or "").strip():
        p["name"] = f"{p.get('type','proxy')}-{p.get('server','')}"[:40]
    return p


def _ms(name):
    m = re.search(r"(\d+)ms", name)
    return int(m.group(1)) if m else 9999


def build_groups(enc_names, plain_names, cc_names):
    """地区池分组。健康检查统一收紧：120s 一轮、lazy=false（隐藏组也测）、连败 3 次即切换。

    免费节点寿命只有几小时，interval 300 + lazy 默认 true 会让自动选择长时间停在死节点上，
    表现为"选到节点但上不了网"；故 interval 降到 90-120s、lazy 显式关掉。
    """
    def hc(g, interval=120, tolerance=50):
        g.update({"url": TEST_URL, "interval": interval, "tolerance": tolerance,
                  "lazy": False, "max-failed-times": 3})
        return g

    fast = sorted(enc_names, key=_ms)[:12]
    region_groups, pools = [], []
    for cc, label in (("HK", "🇭🇰 香港池"), ("TW", "🇨🇳 台湾池"), ("JP", "🇯🇵 日本池"),
                      ("SG", "🇸🇬 新加坡池"), ("US", "🇺🇸 美国池")):
        ns = cc_names.get(cc, [])
        if ns:
            region_groups.append(hc({"name": label, "type": "url-test", "proxies": ns}))
            pools.append(label)

    groups = [
        {"name": "🚀 节点选择", "type": "select",
         "proxies": ["♻️ 自动选择", "⚡ 低延迟", "🔒 加密节点"] + (["⚠️ 明文代理"] if plain_names else [])
                    + pools + ["DIRECT"] + enc_names},
        hc({"name": "♻️ 自动选择", "type": "url-test", "proxies": enc_names or plain_names}, interval=90),
    ]
    if fast:
        groups.append(hc({"name": "⚡ 低延迟", "type": "url-test", "proxies": fast}, interval=60, tolerance=30))
    groups += region_groups
    groups.append({"name": "🔒 加密节点", "type": "select", "proxies": ["♻️ 自动选择"] + enc_names})
    if plain_names:
        groups.append({"name": "⚠️ 明文代理", "type": "select", "proxies": ["DIRECT"] + plain_names})
    # AI 组：Google（Gemini/generativelanguage）、OpenAI、Anthropic 对美国/香港出口返回
    # 400 "User location is not supported"，只有台/日/新稳定可用（逐节点真实 chat 实测）。
    # 固定为 select（不探测）：mihomo 健康检查解析域名走本地 DNS，与正常转发的「节点远端解析」
    # 不是同一条路，实测 AI 组 26 个节点全判 alive=false/delay=65535，连 curl 200 的节点也一样，
    # 缩到 1 个节点仍全失败 —— url-test 这条路在这里不可用。改为静态排序，默认第一个（台湾）出口。
    # 万一它失效，magpie 侧 provider fallback（google → Kimi3 → GPT-4.1 → GLM-5.4）自动兜底，
    # 用户也可在 Verge 界面手动切。按「台→日→新→美、同地区按名字里的延迟升序」排序。
    enc_set = set(enc_names)
    # AI 出口地区优先级：2026-12-14 实测发现台/日/新/美节点批量过期（TCP 全不通），
    # 仅 IT/PL/FR 有存活节点且 Google 连通(204)。故把欧洲存活地区提到最前做兜底出口，
    # 后面仍保留台/日/新/美槽位——下次探测刷出新的亚洲节点时会按此优先级自动补位。
    # 注意：欧洲节点带 API key 调 Gemini 是否地区支持尚未验证（无 key 仅返回 403 PERMISSION_DENIED），
    # magpie 侧有 provider fallback，若欧洲出口报地区不支持可手动切回台/日/新槽位。
    AI_REGIONS = ("IT", "PL", "FR", "TW", "JP", "SG", "US")
    ai = []
    for cc in AI_REGIONS:
        ai += [n for n in cc_names.get(cc, []) if n in enc_set][:15]
    ai = ai[:70] or [n for n in enc_names if "HK" not in n][:70] or enc_names

    def _ai_key(name):
        cc_idx = next((i for i, c in enumerate(AI_REGIONS)
                       if name in cc_names.get(c, [])), 9)
        return (cc_idx, _ms(name))
    ai = sorted(ai, key=_ai_key)
    groups.append({"name": "🤖 AI 服务", "type": "select", "proxies": ai})
    # GitHub 单独分流：默认走低延迟池，避免和 AI 出口共用同一组后被手动切到日/新节点
    # 拖慢拉仓库；节点不可用时仍可从组内切回主选择或 DIRECT。
    gh = []
    if fast:
        gh.append("⚡ 低延迟")
    gh += ["🚀 节点选择", "♻️ 自动选择"]
    gh += [p for p in ("🇺🇸 美国池", "🇯🇵 日本池", "🇸🇬 新加坡池") if p in pools]
    gh.append("DIRECT")
    groups.append({"name": "🐙 GitHub", "type": "select", "proxies": gh})
    groups.append({"name": "🌍 国外媒体", "type": "select", "proxies": ["🚀 节点选择", "♻️ 自动选择", "DIRECT"]})
    groups.append({"name": "📲 电报消息", "type": "select", "proxies": ["🚀 节点选择", "♻️ 自动选择", "DIRECT"]})
    groups.append({"name": "🐟 漏网之鱼", "type": "select", "proxies": ["🚀 节点选择", "DIRECT"]})
    return [g for g in groups if g.get("proxies")]


def build_rules():
    """分流规则：自上而下首个匹配生效，顺序即优先级。

    AI 域名置顶走 🤖 AI 服务：Google/OpenAI/Anthropic 国内不可达，且必须排在
    GEOIP,CN 之前——否则被 DNS 污染的域名解析到国内 IP 会误判直连而打不开。
    紧随其后国内域名/IP/内网与 GitHub 国内镜像全部 DIRECT，保证国内连接不走代理。
    末段用 GEOSITE,geolocation-!cn 覆盖长尾外网域名走代理，MATCH 收尾为 DIRECT，
    即「订阅只管外网与模型」，其余软件/国内连接一律直连。
    """
    return [
        # 1) AI/模型 API：置顶走代理，国内直连打不开
        # ---- OpenAI ----
        "DOMAIN-SUFFIX,openai.com,🤖 AI 服务", "DOMAIN-SUFFIX,chatgpt.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,api.openai.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,oaistatic.com,🤖 AI 服务", "DOMAIN-SUFFIX,oaiusercontent.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,sora.com,🤖 AI 服务",
        # ---- Anthropic ----
        "DOMAIN-SUFFIX,anthropic.com,🤖 AI 服务", "DOMAIN-SUFFIX,claude.ai,🤖 AI 服务",
        "DOMAIN-SUFFIX,claude.com,🤖 AI 服务", "DOMAIN-SUFFIX,clau.de,🤖 AI 服务",
        "DOMAIN-SUFFIX,claudeusercontent.com,🤖 AI 服务",
        # ---- Google / Gemini 全家桶 ----
        "DOMAIN-SUFFIX,gemini.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,aistudio.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,generativelanguage.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,aiplatform.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,generativeai.google,🤖 AI 服务",
        "DOMAIN-SUFFIX,ai.google.dev,🤖 AI 服务",
        "DOMAIN-SUFFIX,makersuite.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,bard.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,cloudcode-pa.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,alkalimakersuite-pa.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,geller-pa.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,proactivebackend-pa.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,geminiweb-pa.clients6.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,geminiweb-pa.clients.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,notebooklm.google,🤖 AI 服务",
        "DOMAIN-SUFFIX,notebooklm-pa.googleapis.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,deepmind.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,deepmind.google,🤖 AI 服务",
        "DOMAIN-SUFFIX,google.ai,🤖 AI 服务",
        "DOMAIN-SUFFIX,apis.google.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,accounts.google.com,🤖 AI 服务",
        # ---- xAI ----
        "DOMAIN-SUFFIX,x.ai,🤖 AI 服务", "DOMAIN-SUFFIX,grok.com,🤖 AI 服务",
        # ---- Perplexity / Mistral ----
        "DOMAIN-SUFFIX,perplexity.ai,🤖 AI 服务", "DOMAIN-SUFFIX,pplx.ai,🤖 AI 服务",
        "DOMAIN-SUFFIX,mistral.ai,🤖 AI 服务", "DOMAIN-SUFFIX,lechat.io,🤖 AI 服务",
        # ---- Meta（Meta AI / Llama / Model API） ----
        "DOMAIN-SUFFIX,meta.ai,🤖 AI 服务", "DOMAIN-SUFFIX,llama.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,metaaiusercontent.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,api.meta.ai,🤖 AI 服务", "DOMAIN-SUFFIX,dev.meta.ai,🤖 AI 服务",
        # ---- Groq / OpenRouter / Together / Replicate / Fireworks / DeepInfra ----
        "DOMAIN-SUFFIX,groq.com,🤖 AI 服务", "DOMAIN-SUFFIX,api.groq.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,openrouter.ai,🤖 AI 服务",
        "DOMAIN-SUFFIX,together.ai,🤖 AI 服务", "DOMAIN-SUFFIX,together.xyz,🤖 AI 服务",
        "DOMAIN-SUFFIX,replicate.com,🤖 AI 服务", "DOMAIN-SUFFIX,replicate.delivery,🤖 AI 服务",
        "DOMAIN-SUFFIX,fireworks.ai,🤖 AI 服务", "DOMAIN-SUFFIX,deepinfra.com,🤖 AI 服务",
        # ---- 其它模型平台 / 编程工具 ----
        "DOMAIN-SUFFIX,openai.azure.com,🤖 AI 服务",
        "DOMAIN-SUFFIX,cursor.com,🤖 AI 服务", "DOMAIN-SUFFIX,cursor.sh,🤖 AI 服务",
        "DOMAIN-SUFFIX,api2.cursor.sh,🤖 AI 服务",
        "DOMAIN-SUFFIX,devin.ai,🤖 AI 服务", "DOMAIN-SUFFIX,devin.com,🤖 AI 服务",
        # ---- Meta Muse 个人智能体（muse.ai；同名国内特赞 MuseAI：museailab.com / museai.cc / musedam.cc 为国内服务，直连不走代理） ----
        "DOMAIN-SUFFIX,muse.ai,🤖 AI 服务",
        # Meta 认证 / 图谱域（auth.meta.com、meta.graph.meta.com）
        "DOMAIN-SUFFIX,meta.com,🤖 AI 服务",
        # Muse VM 长连接网关（hatch.metaaivm.com，WebSocket）
        "DOMAIN-SUFFIX,metaaivm.com,🤖 AI 服务",
        # Simular / box：云端 AI 电脑（box.simular.ai、mcp.box、box-api、relay、api、platform）
        "DOMAIN-SUFFIX,simular.ai,🤖 AI 服务",
        # Sai API（Simular 计算机智能体 API 门户，sai.work）
        "DOMAIN-SUFFIX,sai.work,🤖 AI 服务",
        # 2) 国内全部直连（AI 域名已置顶，不会被这里误伤）
        "GEOIP,LAN,DIRECT,no-resolve", "GEOSITE,cn,DIRECT", "GEOIP,CN,DIRECT",
        # 国内大模型平台显式直连（.com 易被 GEOSITE,cn 漏掉，钉 DIRECT 防误走代理；海外国际版不在此列）
        "DOMAIN-SUFFIX,deepseek.com,DIRECT", "DOMAIN-SUFFIX,deepseek.cn,DIRECT",
        "DOMAIN-SUFFIX,moonshot.cn,DIRECT",
        "DOMAIN-SUFFIX,bigmodel.cn,DIRECT", "DOMAIN-SUFFIX,zhipuai.cn,DIRECT", "DOMAIN-SUFFIX,chatglm.cn,DIRECT",
        "DOMAIN-SUFFIX,minimaxi.com,DIRECT", "DOMAIN-SUFFIX,minimax.chat,DIRECT", "DOMAIN-SUFFIX,minimax.cn,DIRECT",
        "DOMAIN-SUFFIX,stepfun.com,DIRECT", "DOMAIN-SUFFIX,baichuan-ai.com,DIRECT", "DOMAIN-SUFFIX,01.ai,DIRECT",
        "DOMAIN-SUFFIX,xfyun.cn,DIRECT", "DOMAIN-SUFFIX,iflytek.com,DIRECT",
        "DOMAIN-SUFFIX,volces.com,DIRECT", "DOMAIN-SUFFIX,doubao.com,DIRECT",
        "DOMAIN-SUFFIX,dashscope.aliyuncs.com,DIRECT", "DOMAIN-SUFFIX,tongyi.aliyun.com,DIRECT",
        "DOMAIN-SUFFIX,steamchina.cn,DIRECT",  # 蒸汽平台（完美世界国内运营）属国内服务，直连
        # 特赞 MuseAI（国内阿里云，配套后端 musetransfer/muselink/tezign）：直连不走代理，避免海外代理出口被风控
        "DOMAIN-SUFFIX,museailab.com,DIRECT", "DOMAIN-SUFFIX,museai.cc,DIRECT", "DOMAIN-SUFFIX,musedam.cc,DIRECT",
        "DOMAIN-SUFFIX,musetransfer.com,DIRECT", "DOMAIN-SUFFIX,muselink.cc,DIRECT", "DOMAIN-SUFFIX,tezign.com,DIRECT",
        # 3) GitHub 国内镜像/加速域名直连：软件内置镜像落代理会绕远变慢，失效域名留着无害
        "DOMAIN-SUFFIX,ghproxy.com,DIRECT", "DOMAIN-SUFFIX,gh-proxy.com,DIRECT",
        "DOMAIN-SUFFIX,ghproxy.net,DIRECT", "DOMAIN-SUFFIX,ghproxy.link,DIRECT",
        "DOMAIN-SUFFIX,ghfast.top,DIRECT", "DOMAIN-SUFFIX,ghproxy.homeboyc.cn,DIRECT",
        "DOMAIN-SUFFIX,github.akams.cn,DIRECT", "DOMAIN-SUFFIX,gitmirror.com,DIRECT",
        "DOMAIN-SUFFIX,gh.llkk.cc,DIRECT", "DOMAIN-SUFFIX,gitclone.com,DIRECT",
        "DOMAIN-SUFFIX,bgithub.xyz,DIRECT", "DOMAIN-SUFFIX,kkgithub.com,DIRECT",
        "DOMAIN-SUFFIX,github.ur1.fun,DIRECT", "DOMAIN-SUFFIX,git.bdnb.cn,DIRECT",
        "DOMAIN-SUFFIX,gitee.com,DIRECT", "DOMAIN-SUFFIX,gitcode.com,DIRECT",
        # 4) 国外域名按用途分流
        "DOMAIN-KEYWORD,telegram,📲 电报消息", "DOMAIN-SUFFIX,t.me,📲 电报消息",
        "DOMAIN-SUFFIX,youtube.com,🌍 国外媒体", "DOMAIN-SUFFIX,googlevideo.com,🌍 国外媒体",
        "DOMAIN-SUFFIX,netflix.com,🌍 国外媒体", "DOMAIN-SUFFIX,nflxvideo.net,🌍 国外媒体",
        "DOMAIN-SUFFIX,disneyplus.com,🌍 国外媒体",
        "DOMAIN-SUFFIX,reddit.com,🌍 国外媒体", "DOMAIN-SUFFIX,twitch.tv,🌍 国外媒体",
        "DOMAIN-SUFFIX,gitlab.com,🚀 节点选择",
        "DOMAIN-SUFFIX,github.com,🐙 GitHub", "DOMAIN-SUFFIX,githubusercontent.com,🐙 GitHub",
        "DOMAIN-SUFFIX,gist.github.com,🐙 GitHub", "DOMAIN-SUFFIX,github.io,🐙 GitHub",
        "DOMAIN-SUFFIX,github.dev,🐙 GitHub", "DOMAIN-SUFFIX,githubassets.com,🐙 GitHub",
        "DOMAIN-SUFFIX,docker.com,🚀 节点选择", "DOMAIN-SUFFIX,docker.io,🚀 节点选择",
        "DOMAIN-SUFFIX,ghcr.io,🚀 节点选择", "DOMAIN-SUFFIX,registry.npmjs.org,DIRECT",
        "DOMAIN-SUFFIX,nodejs.org,DIRECT", "DOMAIN-SUFFIX,pypi.org,DIRECT",
        "DOMAIN-SUFFIX,stackoverflow.com,🚀 节点选择",
        "DOMAIN-SUFFIX,huggingface.co,🚀 节点选择", "DOMAIN-SUFFIX,hf.co,🚀 节点选择",
        "DOMAIN-SUFFIX,pixiv.net,🌍 国外媒体", "DOMAIN-SUFFIX,discord.com,🌍 国外媒体",
        "DOMAIN-SUFFIX,spotify.com,🌍 国外媒体",
        # Steam 全域名走代理：商店/社区/静态资源/用户内容/下载 CDN，避免靠 MATCH 兜底时运气成分。
        # 注意 steamchina.cn（国内蒸汽平台）已在上面国内直连区，按首个匹配生效，不会被这里吞掉。
        "DOMAIN-SUFFIX,steampowered.com,🚀 节点选择",
        "DOMAIN-SUFFIX,steamcommunity.com,🚀 节点选择",
        "DOMAIN-SUFFIX,steamstatic.com,🚀 节点选择",
        "DOMAIN-SUFFIX,steamusercontent.com,🚀 节点选择",
        "DOMAIN-SUFFIX,steamcdn-a.akamaihd.net,🚀 节点选择",
        # Google Play 商店（2026-12-29 主人要求加进订阅，手机装 App 用）：必须排在下面的
        # google.com→🤖 AI 服务 之前，否则 play.google.com 会被 AI 组（固定 select 节点）吃掉。
        # 走 🚀 节点选择（默认 ♻️ 自动选择，节点死了会自动换）。
        "DOMAIN-SUFFIX,play.google.com,🚀 节点选择",
        "DOMAIN-SUFFIX,play.googleapis.com,🚀 节点选择",
        "DOMAIN-SUFFIX,googleplay.com,🚀 节点选择",
        "DOMAIN-SUFFIX,gvt1.com,🚀 节点选择", "DOMAIN-SUFFIX,gvt2.com,🚀 节点选择",
        "DOMAIN-SUFFIX,gvt3.com,🚀 节点选择",
        "DOMAIN-SUFFIX,ggpht.com,🚀 节点选择",
        "DOMAIN-SUFFIX,googleusercontent.com,🚀 节点选择",
        "DOMAIN-SUFFIX,android.com,🚀 节点选择",
        "DOMAIN-SUFFIX,dl.google.com,🚀 节点选择",
        "DOMAIN-SUFFIX,google.com,🤖 AI 服务", "DOMAIN-SUFFIX,gstatic.com,🚀 节点选择",
        "DOMAIN-SUFFIX,googleapis.com,🚀 节点选择",
        # 4.5) Telegram 裸 IP（手机/桌面端直连的是 149.154.x.x 等 IP，域名规则和 geosite 都匹配不到）：
        #      2026-12-29 实测手机 Telegram 走规则模式连不上——裸 IP 落到最后 MATCH,DIRECT 被直连。
        #      按官方 https://core.telegram.org/resources/cidr.txt 加 IP 段走代理（no-resolve）。
        "IP-CIDR,91.108.56.0/22,🚀 节点选择,no-resolve",
        "IP-CIDR,91.108.4.0/22,🚀 节点选择,no-resolve",
        "IP-CIDR,91.108.8.0/22,🚀 节点选择,no-resolve",
        "IP-CIDR,91.108.16.0/22,🚀 节点选择,no-resolve",
        "IP-CIDR,91.108.12.0/22,🚀 节点选择,no-resolve",
        "IP-CIDR,149.154.160.0/20,🚀 节点选择,no-resolve",
        "IP-CIDR,91.105.192.0/23,🚀 节点选择,no-resolve",
        "IP-CIDR,91.108.20.0/22,🚀 节点选择,no-resolve",
        "IP-CIDR,185.76.151.0/24,🚀 节点选择,no-resolve",
        "IP-CIDR6,2001:b28:f23d::/48,🚀 节点选择,no-resolve",
        "IP-CIDR6,2001:b28:f23f::/48,🚀 节点选择,no-resolve",
        "IP-CIDR6,2001:67c:4e8::/48,🚀 节点选择,no-resolve",
        "IP-CIDR6,2001:b28:f23c::/48,🚀 节点选择,no-resolve",
        "IP-CIDR6,2a0a:f280::/32,🚀 节点选择,no-resolve",
        # 5) 兜底：订阅只管「外网 + 模型」，其余（国内软件/IP/内网）一律直连
        # geolocation-!cn 覆盖非中国大陆域名，放到 MATCH 之前让长尾外网也走代理，
        # 不依赖 DNS 解析结果（域名匹配，不受污染影响）；MATCH 改 DIRECT 后，
        # 未被任何规则命中的国内软件/微信/未知连接不再被兜底成代理。
        "GEOSITE,geolocation-!cn,🚀 节点选择",
        "MATCH,DIRECT",
    ]


def validate(fn):
    """生成后自校验：mihomo -t 语法检查 + 关键结构检查。
    -t 遇到 GEOIP 规则会找 geoip.metadb，找不到就联网下载（会超时），
    所以显式指定一个已有 geoip.metadb 的数据目录。
    """
    # 校验需要 GEOIP/GEOsite 数据库。仓库里的 geoip.metadb 经常是空壳（<1MB），mihomo 会判 invalid 并尝试联网下载。
    # 本机模式直接借 Clash Verge 自带的 Country.mmdb + geosite.dat + geoip.dat（可用），Actions 模式退回仓库自带文件。
    workd = os.path.join(HERE, "_work")
    verge = os.path.join(os.environ.get("APPDATA", ""), "io.github.clash-verge-rev.clash-verge-rev")
    if not GITHUB_MODE and os.path.isdir(verge):
        os.makedirs(workd, exist_ok=True)
        for f in ("Country.mmdb", "geosite.dat", "geoip.dat"):
            src, dst = os.path.join(verge, f), os.path.join(workd, f)
            if os.path.exists(src) and not os.path.exists(dst):
                shutil.copy2(src, dst)
    data_dir = HERE
    for cand in (workd, os.path.join(HERE, "run")):
        m = os.path.join(cand, "geoip.metadb")
        c = os.path.join(cand, "Country.mmdb")
        if os.path.exists(c) or (os.path.exists(m) and os.path.getsize(m) > 1000000):
            data_dir = cand
            break
    # 必须显式 utf-8：本机 locale 是 GBK，mihomo 输出含中文/emoji，text=True 用默认编码解码会抛
    # UnicodeDecodeError，表现为"自校验失败"但错误信息是空的。
    r = subprocess.run([MIHOMO, "-t", "-d", data_dir, "-f", fn],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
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
    # 改名后原始节点名（带地区标记）就丢了：入池前记一份，复验名单按地区保送时要用。
    # 2026-12-20 22:24 的 CI 实测：只按改名后的 lemonnova-0003 匹配，一条地区标记都认不出。
    orig_names = {}
    src_of = {}
    # A2 健康度：连续 0 存活轮数达标的源降权（配额压缩 + 去重/取样排最后）
    health = load_health()
    demoted = {k for k, h in health.items() if h.get("demoted")}
    demoted &= set(SOURCES)
    if demoted:
        print(f"  ⚠️ 降权源（配额压到 {DEMOTE_QUOTA}，排最末）：{', '.join(sorted(demoted))}")

    active = {k: u for k, u in SOURCES.items() if k not in DISABLED_SOURCES}

    def grab(item):
        k, u = item
        raw, meta = fetch_stats(u)
        return k, raw, meta

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        grabbed = {k: (raw, meta) for k, raw, meta in ex.map(grab, active.items())}
    raws = {k: v[0] for k, v in grabbed.items()}
    fetch_info = {k: v[1] for k, v in grabbed.items()}
    node_counts = {}
    # 每个源封顶，防止 rad_all 一家 8000+ 拖垮测试（按源优先级排序，降权源排最末）
    CAP = 1500
    by_src = {}
    for k in ordered_sources(demoted):
        if k in DISABLED_SOURCES:
            continue
        u = SOURCES[k]
        raw = raws.get(k)
        if not raw:
            print(f"  ❌ {k} 取不到（{fetch_info.get(k, {}).get('error', 'unknown')}）")
            stat[k] = 0; node_counts[k] = 0; continue
        ps = parse_proxies(raw)
        node_counts[k] = len(ps)
        cap = effective_quota(k, demoted)
        kept = 0
        hktw_kept = 0
        bucket = []
        src_reg = src_region(k)
        for idx, p in enumerate(ps):
            # 候选上限 4000；但 HK/TW 节点不受上限与配额截断（大源里排在后面的地区节点
            # 会被 ps[:4000] 和 QUOTA 切掉：nilvox 的 TW 存活节点在 6767 位，2026-12-28 加）
            is_hktw = src_reg in ("HK", "TW") or bool(HKTW_NAME_RE.search(str(p.get("name", ""))))
            if idx >= 4000 and not is_hktw:
                continue
            p = clean(p)
            if not p:
                continue
            key = (str(p.get("type")), str(p.get("server")), str(p.get("port")), str(p.get("uuid", "") or p.get("password", "")))
            if key in seen:
                continue
            if kept >= cap and (not is_hktw or hktw_kept >= HK_TW_CAP):
                continue
            seen.add(key)
            orig_names[f"{k}-{kept:04d}"] = str(p.get("name", ""))
            src_of[f"{k}-{kept:04d}"] = k
            p["name"] = f"{k}-{kept:04d}"
            bucket.append(p); kept += 1
            if is_hktw:
                hktw_kept += 1
            if kept >= cap + HK_TW_CAP:
                break
        by_src[k] = bucket
        stat[k] = kept
        print(f"  ✅ {k:<12} {len(raw)/1024:>7.0f}KB  去重保留 {kept}{'（配额截断）' if kept >= cap else ''}")
    # 探测池封顶 3600：US 优先（AI 组硬锁美国、US 存活是告警指标；US 节点延迟高，
    # 不优先取样就永远轮不到测），其余名额按源轮询交错取样，保留其他地区多样性。
    POOL, US_POOL = 3600, 2400
    allp, picked = [], set()
    us_buckets = {k: [p for p in b if is_us_name(orig_names.get(p["name"], p["name"]))]
                  for k, b in by_src.items() if b}
    total_us = sum(len(v) for v in us_buckets.values())
    if total_us:
        # 按各源 US 候选数比例分配 US 名额（最大余数法），源内等距抽样覆盖全量
        raw_alloc = {k: US_POOL * len(v) / total_us for k, v in us_buckets.items() if v}
        alloc = {k: min(len(us_buckets[k]), int(v)) for k, v in raw_alloc.items()}
        rem = US_POOL - sum(alloc.values())
        if rem > 0:
            frac = sorted(((raw_alloc[k] - int(raw_alloc[k]), k) for k in raw_alloc
                           if alloc[k] < len(us_buckets[k])), reverse=True)
            for _, k in frac[:rem]:
                alloc[k] += 1
        for k, v in us_buckets.items():
            q = alloc.get(k, 0)
            if q <= 0:
                continue
            if q >= len(v):
                sel = v
            else:
                step = len(v) / q
                sel = [v[int(i * step)] for i in range(q)]
            for p in sel:
                if p["name"] not in picked:
                    picked.add(p["name"]); allp.append(p)
    buckets = [b for b in by_src.values() if b]
    # 地区保送进探测池（2026-12-28 加）：非 US 轮询取样只取每个源前 ~19 个节点，大源里排在
    # 后面的 HK/TW/JP/SG/DE 等地区节点永远进不了探测池（本机实测全池 937 节点里 HK/TW/JP/SG/DE
    # 几乎全死、只有 US 活着，补源后地区节点仍被截在取样之外）。这里按地区各预留 REGION_POOL
    # 个名额，跨源等距抽样，保证地区节点能进测活；剩余名额再走原来的按源轮询。
    REGION_POOL = 60
    REGION_POOL_HKTW = 150
    REGION_PATS = (("SG", ("🇸🇬", "新加坡", "singapore")), ("JP", ("🇯🇵", "日本", "japan")),
                   ("HK", ("🇭🇰", "香港", "hong kong")), ("TW", ("🇹🇼", "台湾", "台灣", "taiwan")),
                   ("KR", ("🇰🇷", "韩国", "韓國", "korea")), ("GB", ("🇬🇧", "英国", "英國", "united kingdom")),
                   ("DE", ("🇩🇪", "德国", "德國", "germany")), ("FR", ("🇫🇷", "法国", "法國", "france")),
                   ("NL", ("🇳🇱", "荷兰", "荷蘭", "netherlands")), ("CA", ("🇨🇦", "加拿大", "canada")),
                   ("AU", ("🇦🇺", "澳大利亚", "澳洲", "australia")), ("IN", ("🇮🇳", "印度", "india")))
    for code, hints in REGION_PATS:
        if len(allp) >= POOL:
            break
        cand = []
        for b in buckets:
            for p in b:
                if p["name"] in picked:
                    continue
                low = orig_names.get(p["name"], p["name"]).lower()
                if any(h in low for h in hints) or src_region(src_of.get(p["name"], "")) == code:
                    cand.append(p)
        if not cand:
            continue
        k = min(len(cand), REGION_POOL_HKTW if code in ("HK", "TW") else REGION_POOL)
        step = len(cand) / k
        sel = [cand[int(i * step)] for i in range(k)]
        for p in sel:
            if len(allp) >= POOL:
                break
            if p["name"] not in picked:
                picked.add(p["name"]); allp.append(p)
    idx = 0
    while len(allp) < POOL and any(idx < len(b) for b in buckets):
        for b in buckets:
            if idx < len(b):
                p = b[idx]
                if p["name"] not in picked:
                    picked.add(p["name"]); allp.append(p)
                    if len(allp) >= POOL:
                        break
        idx += 1
    save_source_health(fetch_info, node_counts)
    total_cand = sum(len(b) for b in buckets)
    us_in_pool = sum(1 for p in allp if is_us_name(orig_names.get(p["name"], p["name"])))
    print(f"  🎯 探测池 {len(allp)}（US {us_in_pool} / 总候选 {total_cand}）")

    print(f"[2/5] 启动内核测试 {len(allp)} 个节点")
    # 清端口：上一次运行的临时内核若没退干净，新内核绑不上 9094/7894，API 探测会拿到 502
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=10).stdout
        for line in out.splitlines():
            if (":9094" in line or ":7894" in line) and "LISTENING" in line.upper():
                pid = line.split()[-1]
                if pid.isdigit() and int(pid) != os.getpid():
                    subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
    except Exception:
        pass
    work = os.path.join(HERE, "_work")
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work, exist_ok=True)
    test_cfg = {"mixed-port": MIXED_PORT, "allow-lan": False, "mode": "global",
                "log-level": "warning", "external-controller": f"127.0.0.1:{API_PORT}",
                "proxies": allp}
    cfg_path = os.path.join(work, "config.yaml")

    # 语法预检（2026-12-26 起两轮因单颗畸形节点 fatal，整轮白跑线上停更）：
    # 一颗坏节点就能让内核起不来。先 mihomo -t 全量预检，失败就二分定位坏节点并剔除
    # （对任何未知畸形字段都兜得住），逐轮复检直到能起；仍起不来才放弃本轮。
    def syntax_ok(proxies):
        fp = os.path.join(work, "syntax.yaml")
        with open(fp, "w", encoding="utf-8") as f:
            dump_yaml({"mixed-port": MIXED_PORT, "allow-lan": False, "mode": "global",
                       "log-level": "warning", "proxies": proxies}, f)
        r = subprocess.run([MIHOMO, "-t", "-d", work, "-f", fp],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
        return r.returncode == 0 and "test is successful" in (r.stdout or "")

    def bisect_bad(proxies):
        if syntax_ok(proxies):
            return []
        if len(proxies) == 1:
            return list(proxies)
        mid = len(proxies) // 2
        return bisect_bad(proxies[:mid]) + bisect_bad(proxies[mid:])

    if not syntax_ok(allp):
        bad = bisect_bad(allp)
        bad_names = {p["name"] for p in bad}
        show = ", ".join(f"{p['name']}({p.get('type')})" for p in bad[:10])
        print(f"  ⚠️ 剔除 {len(bad)} 颗内核起不来的畸形节点：{show}{'…' if len(bad) > 10 else ''}")
        allp = [p for p in allp if p["name"] not in bad_names]
        if not allp or not syntax_ok(allp):
            print("❌ 剔除后仍过不了语法预检，本轮放弃"); return
    # 预检剔除坏节点后必须重写内核配置：原来在预检前就落盘，剔除的坏节点仍留在 config.yaml 里，
    # 内核启动照样 fatal（2026-12-29 itxve_merge 空 cipher vmess 触发，整轮产物无变化）
    test_cfg["proxies"] = allp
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
            except urllib.error.HTTPError:
                started = True  # 有 HTTP 响应即监听已起（502 等启动期抖动）
                break
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"
                time.sleep(1)
        if not started:
            logf.flush()
            tail = open(log_path, encoding="utf-8", errors="ignore").read()[-800:]
            print("❌ 内核没起来（退出码 %r，最后错误 %s）\n%s" % (proc.poll(), last_err, tail))
            return

        proxies = None
        for _ in range(40):
            try:
                proxies = json.load(urllib.request.urlopen(API + "/proxies", timeout=15))["proxies"]
                break
            except Exception:
                time.sleep(1)
        if not proxies:
            print("❌ API /proxies 无响应（内核启动期 502 抖动，重试 40 次仍失败）"); return
        skip = {"Selector", "URLTest", "Fallback", "LoadBalance", "Relay", "Direct", "Reject", "Compatible", "Pass", "RejectDrop"}
        names = [n for n, v in proxies.items() if v.get("type") not in skip]

        print("[3/5] 逐个测延迟")
        def t(n):
            q = urllib.parse.urlencode({"url": TEST_URL, "timeout": 4000})
            try:
                with urllib.request.urlopen(f"{API}/proxies/{urllib.parse.quote(n, safe='')}/delay?{q}", timeout=9) as f:
                    return n, json.load(f).get("delay", -1)
            except Exception:
                return n, -1
        alive = []
        # 并发不能高：同一内核上报大量 delay 会互相拖慢，96 并发实测只召回 7%（149/2128），
        # 降到 24 并发召回明显上升；免费节点对并发也敏感。
        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
            for i, (n, d) in enumerate(ex.map(t, names), 1):
                if d > 0:
                    alive.append((d, n))
                if i % 500 == 0:
                    print(f"    {i}/{len(names)}  可用 {len(alive)}", flush=True)
        alive.sort()
        print(f"    可连通 {len(alive)}/{len(names)}")
        if not alive:
            print("❌ 一个可用节点都没有，稍后重试"); return
        # 复验名单：最快的 400 个 + 地区保送（外网逐个串行往返是最慢的一步，所以设总上限）。
        # 2026-12-20 修：原来直接 alive[:400]，远端节点（新加坡/日本）延迟天然高于美西，
        # 排不进前 400 就永远进不了 ip-api 复验，产物里一条 SG 都没有（实测 lemonnova 有
        # 5 条真出口 SG，21:48 手工验证可通，22:02 的 CI 产物却是 0 条）。改为按名字里的
        # 地区标记先保送 90 个，再用最快的补齐，总数上限 520。
        # 按地区配额保送：名字里的地区标记两种写法都要认 —— 中文名（lemonnova 等国产源写
        # 「新加坡 1-3MB/s a11797」，没有旗帜 emoji）和旗帜 emoji。顺序即优先级，新加坡排第一：
        # 22:16 的 CI 实测只认 emoji 时 400 个复验名额里一条 SG 都没有（SG 延迟 1-5s 永远垫底）。
        # 2026-12-27：US 单独保送 600 个（AI 组硬锁美国，US 节点延迟高、不保送就进不了复验；
        # 本机实测 US 存活率低，复验名额要给足）；总上限提到 1300，给 US 保送留出名额。
        BASE_N, PER_REGION, US_PER_REGION, TOTAL_N = 400, 24, 600, 1300
        REGION_HINT = (("🇸🇬", "新加坡", "singapore"), ("🇯🇵", "日本", "japan"), ("🇭🇰", "香港", "hong kong"),
                       ("🇹🇼", "台湾", "台灣", "taiwan"), ("🇰🇷", "韩国", "韓國", "korea"),
                       ("🇬🇧", "英国", "英國", "united kingdom"), ("🇩🇪", "德国", "德國", "germany"),
                       ("🇫🇷", "法国", "法國", "france"), ("🇳🇱", "荷兰", "荷蘭", "netherlands"),
                       ("🇨🇦", "加拿大", "canada"), ("🇦🇺", "澳大利亚", "澳洲", "australia"),
                       ("🇮🇳", "印度", "india"))
        picked, seen = [], set()
        got = 0
        for ms, n in alive:
            if got >= US_PER_REGION:
                break
            if is_us_name(orig_names.get(n, n)):
                picked.append((ms, n)); seen.add(n); got += 1
        for hints in REGION_HINT:
            got = 0
            for ms, n in alive:
                if got >= PER_REGION:
                    break
                if n in seen:
                    continue
                low = orig_names.get(n, n).lower()
                if any(h in low for h in hints):
                    picked.append((ms, n)); seen.add(n); got += 1
        head = [x for x in alive[:BASE_N] if x[1] not in seen]
        room = max(0, TOTAL_N - len(picked))
        # 保送节点必须在截断前并入，否则慢的 SG 又会被延迟排序切掉
        alive = sorted(picked + head[:room])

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
                # 双重校验：ip-api 拿国家码 + 再打一次 204，避免"能解析域名但出站不通"的假通过
                j = json.loads(op.open("http://ip-api.com/json?fields=status,countryCode,city", timeout=8).read().decode())
                if j.get("status") != "success":
                    continue
                if j.get("countryCode") == "CN":
                    continue  # 国内出口节点（绕路/失效）不进代理池
                if op.open(TEST_URL, timeout=6).status not in (200, 204):
                    continue
                verified.append({"name": n, "ms": ms, "cc": j.get("countryCode", "XX"), "city": j.get("city", "")})
            except Exception:
                pass
        print(f"    真实可用 {len(verified)}/{len(alive)}")
        # UDP 节点（hysteria/hysteria2）在 GitHub Actions 上测不了（runner 禁 UDP），
        # 但本机（Duan）可用；US 名的 UDP 节点直接保送进产物，由 aiproxy 本地测活筛选。
        verified_names = {v["name"] for v in verified}
        udp_extra = [p["name"] for p in allp
                     if p["name"] not in verified_names
                     and p.get("type") in ("hysteria", "hysteria2")
                     and is_us_name(orig_names.get(p["name"], p["name"]))]
        print(f"    US UDP 保送 {len(udp_extra)} 个（Actions 禁 UDP，未复验，由本机测活）")
        # HK/TW 保送（2026-12-28 加）：Actions runner 在海外，很多 HK/TW 节点只对大陆网络开放
        # （实测本机存活 13 个 HK / 4 个 TW，Actions 复验只留下 12 个 HK / 3 个 TW 且本机全死）。
        # 与 US UDP 保送同理：探测池里名字带 HK/TW 标记、Actions 没复验过的节点直接保送进产物，
        # 由 aiproxy 本机测活筛选（AI-HK / AI-TW 组 url-test 自动选最快存活节点）。
        # 2026-12-28 01:50 修：原来只保送 allp 里前 60 个 HK/TW（= 地区保送那 60 个），
        # 轮询取样进来的 HK/TW 节点（本机实测存活的那批）没被保送；改为保送探测池里全部 HK/TW。
        region_extra = []
        extra_seen = set()
        for code, pat, cap in REGION_EXTRA_PATS:
            rx = re.compile(pat, re.I)
            got_n = 0
            # 2026-12-28：保送范围从探测池 allp 扩到全部源桶（按源优先级顺序），
            # 否则被 REGION_POOL 等距抽样漏掉的存活节点（如 nilvox 的 tw4.mtf.llc）进不了产物。
            for b in by_src.values():
                for p in b:
                    if p["name"] in verified_names or p["name"] in extra_seen:
                        continue
                    if rx.search(orig_names.get(p["name"], p["name"])) or src_region(src_of.get(p["name"], "")) == code:
                        region_extra.append((code, p["name"]))
                        extra_seen.add(p["name"])
                        got_n += 1
                        if got_n >= cap:
                            break
                if got_n >= cap:
                    break
        print(f"    地区保送 {len(region_extra)} 个（Actions 复验不到，由本机测活）")
        if not verified:
            print("❌ 复验全挂，稍后重试"); return
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        logf.close()

    print("[5/5] 生成订阅（单一全量产物 + manifest）")
    # A2 健康度：按源统计本轮复验存活数，更新历史并落盘 source-history.json
    verified_by_src = {}
    for v in verified:
        k = src_of.get(v["name"])
        if k:
            verified_by_src[k] = verified_by_src.get(k, 0) + 1
    demoted_now = update_health(health, stat, verified_by_src)
    save_health(health)
    if demoted_now:
        print(f"  ⚠️ 新降权源（连续 {ZERO_DEMOTE} 轮 0 存活）：{', '.join(sorted(demoted_now))}")
    FLAG = {"US": "🇺🇸", "NL": "🇳🇱", "IT": "🇮🇹", "DE": "🇩🇪", "TW": "🇨🇳台", "HK": "🇭🇰", "CA": "🇨🇦",
            "FR": "🇫🇷", "JP": "🇯🇵", "GB": "🇬🇧", "RO": "🇷🇴", "PL": "🇵🇱", "SG": "🇸🇬", "KR": "🇰🇷",
            "RU": "🇷🇺", "TR": "🇹🇷", "VN": "🇻🇳", "IN": "🇮🇳", "AU": "🇦🇺", "BR": "🇧🇷", "SE": "🇸🇪",
            "FI": "🇫🇮", "CH": "🇨🇭", "AT": "🇦🇹", "ES": "🇪🇸", "NO": "🇳🇴", "DK": "🇩🇰", "IE": "🇮🇪"}
    by_name = {p["name"]: p for b in by_src.values() for p in b}
    out = []
    cc_names = {}
    for i, v in enumerate(verified, 1):
        p = dict(by_name[v["name"]])
        cc = v["cc"] if v["cc"] != "--" else "XX"
        p["name"] = f"{FLAG.get(cc, '🏴')} {cc} {(v['city'] or '').replace(' ', '')} {v['ms']}ms #{i:02d}"
        out.append(p)
        cc_names.setdefault(cc, []).append(p["name"])
    for j, n in enumerate(udp_extra, 1):
        p = dict(by_name[n])
        p["name"] = f"🇺🇸 US UDP {j:02d}"
        out.append(p)
        cc_names.setdefault("US", []).append(p["name"])
    reg_cnt = {}
    for code, n in region_extra:
        p = dict(by_name[n])
        reg_cnt[code] = reg_cnt.get(code, 0) + 1
        p["name"] = f"{FLAG.get(code, '🏴')} {code} 保送 {reg_cnt[code]:02d}"
        out.append(p)
        cc_names.setdefault(code, []).append(p["name"])

    ENC = {"ss", "vless", "vmess", "trojan", "anytls", "hysteria", "hysteria2", "tuic", "wireguard", "snell"}
    enc = [p["name"] for p in out if p["type"] in ENC]
    plain = [p["name"] for p in out if p["type"] not in ENC]

    rules = build_rules()

    today = time.strftime("%Y-%m-%d")
    os.makedirs(REPO, exist_ok=True)
    BASE = {"port": 7890, "socks-port": 7891, "allow-lan": False, "mode": "rule",
            "log-level": "info", "ipv6": False}

    def dump_sub(fn, proxies, enc_n, plain_n, cc_map, header):
        doc = dict(BASE)
        doc["proxies"] = proxies
        doc["proxy-groups"] = build_groups(enc_n, plain_n, cc_map)
        doc["rules"] = rules
        tmp = fn + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(header + "\n\n")
            dump_yaml(doc, f)
        # 落盘前自校验：重复键 / 语法错误直接中止，不覆盖线上订阅（mihomo 严格解析，坏一行整个 provider 变 0 节点）
        bad = find_dup_keys(tmp)
        if bad:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise SystemExit(f"❌ 生成文件自校验失败（{os.path.basename(fn)}）：{bad}")
        os.replace(tmp, fn)

    # 单一订阅：全量复验通过节点写入 clash-verified.yaml（不做精选取样，保留平时在用节点；
    # 香港节点保留在节点池与香港池，不在生成阶段剔除）。
    main_fn = os.path.join(REPO, "clash-verified.yaml")
    dump_sub(main_fn, out, enc, plain, cc_names,
             f"# 单一订阅（全量可用节点）· AI 服务按地区优选 · GitHub 走 🐙 GitHub\n"
             f"# 加密节点 {len(enc)} · 明文代理 {len(plain)}")

    # manifest 元数据
    manifest = {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(out), "encrypted": len(enc), "plaintext": len(plain),
        "udp_unverified": len(udp_extra),
        "region_unverified": len(region_extra),
        "sources": stat,
        "source_health": {
            k: {"kept": stat.get(k, 0), "verified": verified_by_src.get(k, 0),
                "rate": (round(verified_by_src.get(k, 0) / stat[k] * 100, 1)
                         if stat.get(k) else 0.0),
                "zero_streak": health.get(k, {}).get("zero_streak", 0),
                "demoted": bool(health.get(k, {}).get("demoted")),
                "disabled": k in DISABLED_SOURCES}
            for k in SOURCES},
        "by_country": {k: len(v) for k, v in sorted(cc_names.items(), key=lambda x: -len(x[1]))},
        "files": {"main": "clash-verified.yaml"},
        "address": "https://raw.githubusercontent.com/NJjojoj/clash-sub/main/clash-verified.yaml",
    }
    with open(os.path.join(REPO, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    ok, err = validate(main_fn)
    if not ok:
        print(f"❌ 订阅自校验失败：{err}")
        return
    print(f"✅ 自校验通过（唯一订阅 clash-verified.yaml）")
    print(f"   全量 {len(out)} 节点（加密 {len(enc)} / 明文 {len(plain)}）→ {main_fn}（默认订阅）")

    if not GITHUB_MODE:
        push_to_github(main_fn)


def push_to_github(fn):
    """本机模式：推送 clash-sub 仓库（Verge 远程订阅自动更新）。"""
    import subprocess
    # 代理端口：优先用已有 http_proxy，缺省走本机 mihomo 混合端口 7898
    proxy = os.environ.get("http_proxy") or os.environ.get("https_proxy") or "http://127.0.0.1:7898"
    try:
        env = dict(os.environ, https_proxy=proxy, http_proxy=proxy)
        # 只提交订阅产物与元数据，避免把 geo 空壳库 / 临时内核目录带进仓库
        subprocess.run(["git", "add", "clash-verified.yaml", "manifest.json", HEALTH_FILE,
                        SOURCE_HEALTH_FILE],
                       cwd=REPO, check=True, env=env, capture_output=True, timeout=60)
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
