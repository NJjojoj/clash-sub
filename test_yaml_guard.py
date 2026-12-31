# -*- coding: utf-8 -*-
"""refresh.py 的 YAML 重复键自校验单测：不联网、不起内核。
运行：python test_yaml_guard.py
"""
import io
import os
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refresh  # noqa: E402

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("  ✅ " if cond else "  ❌ ") + name)


def write(text):
    fd, fn = tempfile.mkstemp(suffix=".yaml")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return fn


# 1) 干净文件：无重复键
fn = write("proxies:\n- name: a\n  type: ss\n  port: 1\n  server: 1.1.1.1\n")
check("干净 YAML 返回 None", refresh.find_dup_keys(fn) is None)
os.remove(fn)

# 2) 复现 2026-12-31 事故：两个节点被行级合并 → 同一条目里 'port' 出现两次
fn = write("proxies:\n- name: a\n  type: ss\n  port: 19999\n  server: 1.1.1.1\n  port: 19999\n  server: 2.2.2.2\n")
err = refresh.find_dup_keys(fn)
check("重复键被检出", err is not None and "重复键" in err and "port" in err)
check("重复键带行号", err is not None and "行" in err)
os.remove(fn)

# 3) 语法错误也能报出来
fn = write("proxies: [unclosed\n")
err = refresh.find_dup_keys(fn)
check("语法错误被检出", err is not None)
os.remove(fn)

# 4) dump_yaml 产物本身应通过自校验（往返一致性）
fn = write("")
with open(fn, "w", encoding="utf-8") as f:
    refresh.dump_yaml({"proxies": [{"name": "x", "type": "ss", "port": 1, "short-id": "09"}]}, f)
check("dump_yaml 产物通过严格解析", refresh.find_dup_keys(fn) is None)
txt = open(fn, encoding="utf-8").read()
check("short-id 保留引号（09 不当八进制）", "'09'" in txt)
os.remove(fn)

ok = sum(1 for _, c in PASS if c)
print(f"\n{ok}/{len(PASS)} 通过")
sys.exit(0 if ok == len(PASS) else 1)
