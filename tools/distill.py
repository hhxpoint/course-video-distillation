#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动结构化初稿生成器（流水线 Stage 2）。

目标：为已转写但尚未精修的讲次，生成"完整、可追溯、带时间戳与视觉轨证据"的
深度结构化初稿，保证 1629 讲全量覆盖；高价值讲次再由多模态精修覆盖初稿。

输入：work/{ID}/transcript.json + work/{ID}/keyframes/kf_*.jpg
输出：repo/{cat}/{ID}_{name}.md（标注"自动结构化初稿"）
台账：inventory/distillation.json（draft / polished 状态）
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

BASE = Path("D:/workbuddy/2026-12-24-00-09-32/video-knowledge")
ROWS = json.loads((BASE / "inventory/courses.json").read_text(encoding="utf-8"))
BY_ID = {r["id"]: r for r in ROWS}
WORK = BASE / "work"
REPO = BASE / "repo"
LEDGER = BASE / "inventory/distillation.json"

# 从已精修 0001-0024 笔记积累的 ASR 校正词典（按长词优先替换）
GLOSSARY = [
    ("faster whisper", "faster-whisper"),
    ("TCP/IP", "TCP/IP"),
    ("TCBIP", "TCP/IP"),
    ("TTP", "TCP"),
    ("TCB", "TCP"),
    ("S1Received", "SYN_RCVD"),
    ("S1Bound", "SYN"),
    ("S1Finish", "SYN / FIN"),
    ("S1", "SYN"),
    ("sak", "ACK"),
    ("acq", "ACK"),
    ("SEK", "SEQ"),
    ("MSL", "MSS"),
    ("IPv4G包", "IPv4 数据报"),
    ("一太晚", "以太网"),
    ("以太网头", "以太网头"),
    ("协议站", "协议栈"),
    ("写一张", "协议栈"),
    ("协商", "协议栈"),  # 仅在明显协议栈语境由人工复核，初稿保留提示
    ("协战", "协议栈"),
    ("例不的发送缓存", "本地的发送缓存"),
    ("还回网卡", "环回网卡"),
    ("APP包", "ARP 包"),
    ("UTP", "UDP"),
    ("udp协议", "UDP 协议"),
    ("许好 / 虚号", "序号"),
    ("许好", "序号"),
    ("虚号", "序号"),
    ("双公", "双工"),
    ("字解", "字节"),
    ("世界", "字节"),
    ("最大传入单元员", "最大传输单元（MTU）"),
    ("吹声的", "缺省的"),
    ("保护机制", "保活机制"),
    ("保护报纹", "保活探查报文"),
    ("保护时间", "保活时间"),
    ("超式重传", "超时重传"),
    ("超市充船", "超时重传"),
    ("超级重传", "超时重传"),
    ("扣端", "客户端"),
    ("扣架", "服务端"),
    ("操作里面", "操作系统里面"),
    ("操作器里面", "操作系统里面"),
    ("对立", "队列"),
    ("现成", "线程"),
    ("接近状态", "监听状态"),
    ("sandwrite", "send/write"),
    ("fgtes", "fgets"),
    ("sack", "SACK"),
    ("PACP", "libpcap"),
    ("npcp", "libpcap"),
    ("TCBIP讲解这本书", "《TCP/IP 详解》"),
    ("httb服务器", "HTTP 服务器"),
    ("data line", "Data Length"),
    ("data line", "Data Length"),
    ("连线", "连接"),
    ("联机", "连接"),
    ("报纹", "报文"),
    ("鞋站", "协议栈"),
    (" socket ", " socket "),
]

# 只替换明确的同音/简称误识，避免误伤正常中文词
SAFE_REPLACEMENTS = [
    ("TCBIP讲解这本书", "《TCP/IP 详解》"),
    ("TCBIP", "TCP/IP"),
    ("S1Received", "SYN_RCVD"),
    ("S1Bound", "SYN"),
    ("TTP", "TCP"),
    ("TCB", "TCP"),
    ("MSL", "MSS"),
    ("一太晚", "以太网"),
    ("协议站", "协议栈"),
    ("协战", "协议栈"),
    ("例不的发送缓存", "本地的发送缓存"),
    ("还回网卡", "环回网卡"),
    ("APP包", "ARP 包"),
    ("UTP", "UDP"),
    ("许好", "序号"),
    ("虚号", "序号"),
    ("双公", "双工"),
    ("字解", "字节"),
    ("最大传入单元员", "最大传输单元（MTU）"),
    ("吹声的", "缺省的"),
    ("保护机制", "保活机制"),
    ("保护报纹", "保活探查报文"),
    ("保护时间", "保活时间"),
    ("超市充船", "超时重传"),
    ("超级重传", "超时重传"),
    ("扣端", "客户端"),
    ("扣架", "服务端"),
    ("对立", "队列"),
    ("现成", "线程"),
    ("sandwrite", "send/write"),
    ("报纹", "报文"),
    ("acq", "ACK"),
    ("sak", "ACK"),
    ("扣子端", "客户端"),
    ("接触窗口", "接收窗口"),
    ("设计到", "涉及到"),
    ("双工的通行", "双工的通信"),
    ("的通行", "的通信"),
    ("接入数据", "接收数据"),
]

# 技术实体识别（用于每章「涉及实体」）
ENTITY_PATTERNS = [
    r"\b(?:TCP|UDP|IP|IPv4|IPv6|ICMP|ARP|RARP|DNS|DHCP|HTTP|HTTPS|FTP|SSH|Telnet|TLS|SSL)\b",
    r"\b(?:SYN|ACK|FIN|RST|PSH|URG|MSS|MTU|PMTU|SEQ|SND\.NXT|RCV\.NXT|MSL|TTL|ID|DF|MF)\b",
    r"\b(?:socket|bind|listen|accept|connect|send|recv|sendto|recvfrom|close|fgets|printf|select|epoll|fork|pthread_create)\b",
    r"\bSOCK_(?:STREAM|DGRAM|RAW)\b",
    r"\bAF_INET\b",
    r"\b(?:netif|pktbuf|nlist_entry|tcb|tcphdr|udphdr|iphdr|arphdr|ethhdr|sk_buff|socket_t)\b",
    r"\b(?:RFC\s?\d+)\b",
    r"\b0x[0-9a-fA-F]{2,4}\b",
    r"\b\d{3,5}\s*(?:字节|字解|世界|bytes?|B)\b",
    r"\b(?:CLOSED|LISTEN|SYN_RCVD|SYN_SENT|ESTABLISHED|FIN_WAIT_1|FIN_WAIT_2|TIME_WAIT|CLOSE_WAIT|LAST_ACK)\b",
]
ENTITY_RE = re.compile("|".join(ENTITY_PATTERNS), re.IGNORECASE)

HINT_RE = re.compile(r"(注意|不要|必须|容易|错误|不能|避免|区别|关键点|重点|所以|因此|如果.*那么|为什么)")


def fmt_ts(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def clean(text):
    t = text.strip()
    for a, b in SAFE_REPLACEMENTS:
        t = t.replace(a, b)
    t = re.sub(r"(\d+)\s*世界", r"\1字节", t)
    # 去掉纯语气词与重复标点
    t = re.sub(r"^[，。、,.!?！？\s]+", "", t)
    t = re.sub(r"\s+", " ", t)
    return t


def short_title(name):
    """去掉课程视频名前缀 '001.第22.00 '，保留讲次主题"""
    return re.sub(r"^\d+\.第[\d.]+\s*", "", name).strip()


def apply_glossary(text):
    """返回 (校正后文本, 命中的术语列表)"""
    hits = []
    for a, b in SAFE_REPLACEMENTS:
        if a in text:
            hits.append((a, b))
    return clean(text), hits


def merge_segments(segs, max_chars=150, gap_split=4.0):
    """把 ASR 碎片合并成语义可读段落，保留时间戳与命中术语"""
    paras = []
    cur = []
    cur_len = 0
    prev_end = None
    all_hits = Counter()
    for s in segs:
        txt, hits = apply_glossary(s["text"])
        if not txt:
            continue
        for h in hits:
            all_hits[h] += 1
        if (cur and (cur_len + len(txt) > max_chars or
                     (prev_end is not None and s["start"] - prev_end >= gap_split) or
                     txt.endswith(("。", "？", "！", "?", "!")))):
            paras.append(cur)
            cur, cur_len = [], 0
        cur.append((s["start"], s["end"], txt))
        cur_len += len(txt)
        prev_end = s["end"]
    if cur:
        paras.append(cur)
    return paras, all_hits


def chapter_boundaries(segs, kf_times, target=8):
    """以关键帧（PPT/场景切换）为主、分钟刻度为辅，选出 4~12 个章节边界"""
    duration = segs[-1]["end"] if segs else 0
    if duration < 120:
        return [0]
    cands = set([0.0])
    for t in kf_times:
        if 0 < t < duration:
            cands.add(float(t))
    step = max(60, int(duration / target / 60 + 0.5) * 60)
    for t in range(step, int(duration), step):
        cands.add(float(t))
    ordered = sorted(cands)
    picked = [0.0]
    min_gap = max(45.0, duration / (target + 4))
    for t in ordered[1:]:
        if t - picked[-1] >= min_gap:
            picked.append(t)
    # 控制章节数
    while len(picked) > 12:
        # 删掉间距最小的非首边界
        gaps = [(picked[i + 1] - picked[i], i + 1) for i in range(len(picked) - 1)]
        _, idx = min(gaps)
        picked.pop(idx)
    return picked


def kf_times(work_dir):
    kf_dir = work_dir / "keyframes"
    out = []
    if kf_dir.exists():
        for p in sorted(kf_dir.glob("kf_*.jpg")):
            m = re.search(r"kf_(\d+\.\d+)s", p.name)
            if m:
                out.append((float(m.group(1)), p.name))
    return out


def build_note(rid, row, force=False):
    out_path = REPO / row["cat"] / row["note"].split("/", 1)[1]
    work_dir = WORK / rid
    tj = work_dir / "transcript.json"
    if not tj.exists():
        return None, "no_transcript"
    if out_path.exists() and not force:
        return None, "exists"
    data = json.loads(tj.read_text(encoding="utf-8"))
    segs = data.get("segments", [])
    duration = data.get("duration", 0)
    frames = kf_times(work_dir)
    paras, hits = merge_segments(segs)
    boundaries = chapter_boundaries(segs, [t for t, _ in frames])

    lines = []
    lines.append(f"# {rid} · {short_title(row['name'])}")
    lines.append("")
    lines.append(f"> 课程：{row['cat'][3:]} ｜ 原视频：`{Path(row['path']).name}` ｜ 时长：{fmt_ts(duration)} "
                 f"｜ 多模态：语音转写 {len(segs)} 段 + 关键帧 {len(frames)} 张")
    lines.append(">")
    lines.append("> 生成方式：**自动结构化初稿**（完整逐段讲稿 + 术语校正 + 视觉轨时间戳对齐）。"
                 "本讲尚未完成多模态精修；精修版将补充原理推导、真实源码/抓包字段、术语校正与易错点。")
    lines.append("")

    # 质量告警
    if len(segs) == 0:
        lines.append("## 质量提示")
        lines.append("")
        lines.append("- 本讲**无有效语音转写**（可能为片头/宣传片/纯配乐画面），内容需完全依赖关键帧视觉阅读补全。")
        lines.append("")
    elif len(segs) < 40:
        lines.append("## 质量提示")
        lines.append("")
        lines.append(f"- 语音转写仅 {len(segs)} 段，可能含大量静音或讲解稀疏，建议结合关键帧复核。")
        lines.append("")

    lines.append("## 内容概览")
    lines.append("")
    ents = Counter()
    for p in paras:
        for m in ENTITY_RE.findall("".join(x[2] for x in p)):
            ents[m] += 1
    top_ents = [k for k, _ in ents.most_common(18)]
    lines.append(f"- 转写规模：{len(segs)} 个时间片段，{len(paras)} 个合并语义段，{len(boundaries)} 个章节。")
    lines.append(f"- 高频技术实体：{'、'.join(top_ents) if top_ents else '（待视觉轨补充）'}")
    lines.append(f"- 视觉关键帧：{len(frames)} 张（{', '.join(f'`{n}`' for _, n in frames[:6])}{' …' if len(frames) > 6 else ''}）")
    lines.append("")

    # 按章节输出完整逐段讲稿
    for ci, start in enumerate(boundaries):
        end = boundaries[ci + 1] if ci + 1 < len(boundaries) else duration
        chunk = [p for p in paras if start <= p[0][0] < end]
        if not chunk:
            chunk = [p for p in paras if p[0][0] >= start][:1]
        near_kfs = [n for t, n in frames if start <= t < end]
        ch_ents = Counter()
        for p in chunk:
            for m in ENTITY_RE.findall("".join(x[2] for x in p)):
                ch_ents[m] += 1
        theme = "、".join(k for k, _ in ch_ents.most_common(3))
        title = "开场与章节定位" if ci == 0 else (f"主题：{theme}" if theme else f"第 {ci} 段")
        lines.append(f"## {ci + 1}. {title}（{fmt_ts(start)} – {fmt_ts(end)}）")
        lines.append("")
        if near_kfs:
            lines.append(f"> 本段画面切换：`{'`, `'.join(near_kfs)}`")
            lines.append("")
        for p in chunk:
            t0 = fmt_ts(p[0][0])
            t1 = fmt_ts(p[-1][1])
            body = "".join(x[2] for x in p)
            lines.append(f"- **[{t0}–{t1}]** {body}")
        lines.append("")
        if ch_ents:
            lines.append(f"*本段涉及实体：{'、'.join(k for k, _ in ch_ents.most_common(8))}*")
            lines.append("")

    # 术语校正表
    if hits:
        lines.append("## 术语校正表（ASR → 校正）")
        lines.append("")
        lines.append("| ASR 原词 | 校正 | 出现次数 |")
        lines.append("|---|---|---:|")
        for (a, b), cnt in hits.most_common(30):
            lines.append(f"| {a} | {b} | {cnt} |")
        lines.append("")

    # 从转写中自动摘出"注意/易错"句
    hints = []
    for p in paras:
        body = "".join(x[2] for x in p)
        for part in re.split(r"(?<=[。！？])", body):
            part = part.strip()
            if 12 <= len(part) <= 160 and HINT_RE.search(part):
                hints.append((fmt_ts(p[0][0]), part))
    if hints:
        lines.append("## 讲师强调与注意点（自动摘录）")
        lines.append("")
        for ts, s in hints[:18]:
            lines.append(f"- `[{ts}]` {s}")
        lines.append("")

    # 时间戳速查
    lines.append("## 时间戳速查")
    lines.append("")
    lines.append("| 时间 | 对应章节 | 画面关键帧 |")
    lines.append("|---|---|---|")
    for ci, start in enumerate(boundaries):
        end = boundaries[ci + 1] if ci + 1 < len(boundaries) else duration
        near_kfs = [n for t, n in frames if start <= t < end]
        lines.append(f"| {fmt_ts(start)} | 第 {ci + 1} 段 | {', '.join(near_kfs) if near_kfs else '—'} |")
    lines.append("")

    # 视觉轨证据
    if frames:
        lines.append("## 视觉轨证据（关键帧索引）")
        lines.append("")
        lines.append("| 关键帧 | 时间 | 邻近转写片段（定位用） |")
        lines.append("|---|---|---|")
        for t, n in frames:
            near = [s for s in segs if abs(s["start"] - t) <= 12]
            snip = clean(near[0]["text"])[:60] if near else "—"
            lines.append(f"| `{n}` | {fmt_ts(t)} | {snip} |")
        lines.append("")

    lines.append("## 前后讲关联")
    lines.append("")
    prev_id = f"{int(rid) - 1:04d}"
    next_id = f"{int(rid) + 1:04d}"
    prev_row = BY_ID.get(prev_id)
    next_row = BY_ID.get(next_id)
    lines.append(f"- 上一讲：{'**' + prev_id + '** ' + prev_row['name'] if prev_row else '—'}")
    lines.append(f"- 下一讲：{'**' + next_id + '** ' + next_row['name'] if next_row else '—'}")
    lines.append("")
    lines.append("> 精修清单：①按关键帧校正 ASR 并提取真实代码/抓包字段 ②补充原理推导与结构图 "
                 "③补易错点与设计提醒 ④复核时间戳与前后讲关联。")
    lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path, "draft"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cat", default="01-手搓TCPIP")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    ledger = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {"draft": [], "polished": []}
    selected = [r for r in ROWS if r["cat"] == args.cat]
    # 已有精修笔记的讲次绝不覆盖
    polished = set(ledger.get("polished", []))
    created = 0
    for row in selected:
        rid = row["id"]
        out_path = REPO / row["cat"] / row["note"].split("/", 1)[1]
        if out_path.exists() and not (rid in ledger.get("draft", []) and args.force):
            if rid not in polished and out_path.exists():
                polished.add(rid)
            continue
        if not (WORK / rid / "transcript.json").exists():
            continue
        p, status = build_note(rid, row, force=args.force)
        if status == "draft":
            created += 1
            if rid not in ledger["draft"]:
                ledger["draft"].append(rid)
            print(f"[draft] {rid} {row['name']} -> {p.name}", flush=True)
            if created >= args.limit:
                break
    ledger["polished"] = sorted(polished)
    ledger["draft"] = sorted(set(ledger["draft"]) - polished)
    LEDGER.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[distill end] created={created} polished={len(ledger['polished'])} draft={len(ledger['draft'])}", flush=True)


if __name__ == "__main__":
    main()
