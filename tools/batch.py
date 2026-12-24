#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量转写 + 关键帧抽取，断点续传，输出中间产物到 work/"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from pipeline import process

BASE = Path("D:/workbuddy/2026-12-24-00-09-32/video-knowledge")
ROWS = json.loads((BASE / "inventory/courses.json").read_text(encoding="utf-8"))
WORK = BASE / "work"
PROGRESS = BASE / "inventory/progress.json"


def load_progress():
    if PROGRESS.exists():
        return json.loads(PROGRESS.read_text(encoding="utf-8"))
    return {"done": {}, "failed": {}}


def save_progress(p):
    PROGRESS.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cat", default=None)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--size", default="small")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    sel = [r for r in ROWS if (args.cat is None or r["cat"] == args.cat)
           and args.start <= int(r["id"]) <= args.start + args.limit - 1]
    p = load_progress()
    for r in sel:
        rid = r["id"]
        out_dir = WORK / rid
        if (out_dir / "transcript.json").exists() and not args.force:
            print(f"[skip] {rid} {r['name']}", flush=True)
            continue
        try:
            t0 = time.time()
            result, frames = process(Path(r["path"]), out_dir, size=args.size)
            p["done"][rid] = {
                "name": r["name"], "cat": r["cat"],
                "duration": result["duration"], "segs": len(result["segments"]),
                "keyframes": len(frames), "elapsed": round(time.time() - t0, 1),
                "note": r["note"],
            }
            p["failed"].pop(rid, None)
        except Exception as e:
            print(f"[FAIL] {rid} {r['name']}: {e}", flush=True)
            p["failed"][rid] = {"name": r["name"], "error": str(e)}
        save_progress(p)
    print(f"[batch end] total done={len(p['done'])} failed={len(p['failed'])}", flush=True)


if __name__ == "__main__":
    main()
