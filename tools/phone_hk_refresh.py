# -*- coding: utf-8 -*-
"""本机（设备 Duan）实测 HK 节点存活，刷新 phone-hk-extra.yaml（给 Actions 生成 phone.yaml 时的 HK 兜底名额）。

GitHub Actions 海外 runner 测不到 HK，phone.yaml 里 HK 会变 0；这个脚本在国内本机起临时 mihomo
逐条测 clash-verified.yaml 里的 HK 候选，取延迟最低的 N 个写进 phone-hk-extra.yaml，由 Actions 的
tools/phone.py 在 HK 实测不足时补名额。

用法：python tools/phone_hk_refresh.py [--limit 24] [--timeout 5000]
退出码 0 表示写了文件（有存活）；1 表示没测到（保留旧文件不动）。
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import phone  # noqa: E402
import yaml  # noqa: E402

REPO = phone.REPO


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=os.path.join(REPO, "clash-verified.yaml"))
    ap.add_argument("--output", default=os.path.join(REPO, "phone-hk-extra.yaml"))
    ap.add_argument("--limit", type=int, default=24)
    ap.add_argument("--min", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=5000)
    ap.add_argument("--workers", type=int, default=24)
    args = ap.parse_args()

    mihomo = phone.find_mihomo()
    if not mihomo:
        print("❌ 找不到 mihomo 内核（可设 MIHOMO_BIN）")
        return 1
    if not os.path.isfile(args.input):
        print(f"❌ 输入不存在：{args.input}")
        return 1
    src = yaml.safe_load(open(args.input, encoding="utf-8"))
    all_proxies = [p for p in (src.get("proxies") or [])
                   if isinstance(p, dict) and p.get("name") and p.get("type") and p.get("server")]
    cands = [p for p in all_proxies if phone.region_of(p["name"]) == "HK"]
    print(f"HK 候选 {len(cands)}/{len(all_proxies)}")
    if not cands:
        print("❌ 没有 HK 候选")
        return 1

    work = os.path.join(REPO, "_work", "phone_hk")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    api_port, mixed_port = phone.free_port(), phone.free_port()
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
        for _ in range(45):
            if proc.poll() is not None:
                break
            try:
                urllib.request.urlopen(api + "/version", timeout=2).read()
                break
            except Exception:
                time.sleep(0.3)
        names = [p["name"] for p in cands]

        def probe(n):
            q = urllib.parse.urlencode({"url": phone.TEST_URL, "timeout": args.timeout})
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
        print(f"HK 实测存活 {len(alive)}/{len(names)}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        logf.close()

    if len(alive) < args.min:
        print(f"❌ 存活不足 {args.min}（{len(alive)}），保留旧 {os.path.basename(args.output)}")
        return 1
    by_name = {p["name"]: p for p in cands}
    out = []
    for ms, n in alive[:args.limit]:
        p = dict(by_name[n])
        out.append(p)
    tmp = args.output + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 本机实测存活的 HK 节点（tools/phone_hk_refresh.py 生成，%s UTC）\n"
                % time.strftime("%Y-%m-%d %H:%M", time.gmtime()))
        f.write("# Actions 生成 phone.yaml 时用来补 HK 兜底名额；实测存活 %d/%d\n" % (len(alive), len(names)))
        yaml.safe_dump(out, f, allow_unicode=True, sort_keys=False)
    os.replace(tmp, args.output)
    print(f"✅ 写入 {args.output}：{len(out)} 个 HK（延迟 {alive[0][0]}~{alive[min(len(out), len(alive)) - 1][0]}ms）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
