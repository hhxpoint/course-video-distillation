#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从全盘视频清单生成学习课程台账（1629 讲），按课程归类并编号"""
import json
import re
from pathlib import Path

BASE = Path("D:/workbuddy/2026-12-24-00-09-32/video-knowledge")
TSV = BASE / "video-inventory-full.tsv"
INV = BASE / "inventory"
INV.mkdir(exist_ok=True)

COURSES = {
    "手搓/TCPIP": ("01-手搓TCPIP", "手搓 TCP/IP 协议栈", 1),
    "手搓/操作系统": ("02-手搓操作系统", "手搓操作系统", 2),
    "英雄C++": ("03-英雄C++", "英雄C++", 3),
    "Notonlysuccess C++可视化": ("04-Cpp可视化", "Notonlysuccess C++ 可视化", 4),
}

ALGO = {"算法提高课", "算法基础课", "408数据结构", "语法基础课", "力扣100题", "蓝桥杯"}


def classify(path: str):
    if "/Academic/课程/" not in path:
        return None, None
    sub = path.split("/Academic/课程/", 1)[1]
    for key, val in COURSES.items():
        if sub.startswith(key):
            return val[0], val[1]
    top = sub.split("/", 1)[0]
    if top in ALGO:
        return "05-算法与数据结构", top
    return None, None


def main():
    rows = []
    for line in TSV.read_text(encoding="utf-8").splitlines():
        if not line.strip() or "\t" not in line:
            continue
        size, path = line.split("\t", 1)
        cat, course = classify(path)
        if not cat:
            continue
        name = Path(path).stem
        rows.append({"cat": cat, "course": course, "name": name,
                     "path": path, "size": int(size)})
    # 每个课程内部按文件名自然排序
    def natkey(r):
        return [int(t) if t.isdigit() else t.lower()
                for t in re.split(r"(\d+)", r["name"])]
    rows.sort(key=lambda r: (r["cat"], r["course"], natkey(r)))
    for idx, r in enumerate(rows, 1):
        r["id"] = f"{idx:04d}"
        # 生成安全且有序的笔记文件名
        safe = re.sub(r'[\\/:*?"<>|\[\]]', "_", r["name"]).strip()
        safe = re.sub(r"\s+", " ", safe)[:110]
        r["note"] = f"{r['cat']}/{r['id']}_{safe}.md"

    (INV / "courses.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    from collections import Counter, defaultdict
    cnt = Counter(r["cat"] for r in rows)
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["cat"]].append(r)
    lines = ["# 课程视频清单（1629 讲）", "",
             "| 分类 | 讲数 | 总大小 |", "|---|---:|---:|"]
    for cat in sorted(by_cat):
        gb = sum(r["size"] for r in by_cat[cat]) / 1024**3
        lines.append(f"| {cat} | {len(by_cat[cat])} | {gb:.2f} GB |")
    lines += ["", f"**合计：{len(rows)} 讲，{sum(r['size'] for r in rows)/1024**3:.2f} GB**", "",
              "## 明细", ""]
    for cat in sorted(by_cat):
        lines.append(f"### {cat}（{len(by_cat[cat])} 讲）")
        lines.append("")
        lines.append("| ID | 视频名 | 大小(MB) |")
        lines.append("|---|---|---:|")
        for r in by_cat[cat]:
            lines.append(f"| {r['id']} | {r['name']} | {r['size']/1024**2:.1f} |")
        lines.append("")
    (INV / "courses.md").write_text("\n".join(lines), encoding="utf-8")
    print("total:", len(rows))
    for cat in sorted(by_cat):
        print(" ", cat, len(by_cat[cat]))


if __name__ == "__main__":
    main()
