#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过 gh api (Git Data API) 批量同步本地 repo/ 到 GitHub，绕过 git clone 网络阻断"""
import argparse
import base64
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

BASE = Path("D:/workbuddy/2026-12-24-00-09-32/video-knowledge")
LOCAL = BASE / "repo"
OWNER, REPO, BRANCH = "hhxpoint", "course-video-distillation", "main"
API = f"repos/{OWNER}/{REPO}"


def gh(method, endpoint, payload=None):
    cmd = ["gh", "api", "-X", method, endpoint]
    if payload is not None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
            tmp = f.name
        cmd += ["--input", tmp]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(f"gh api {method} {endpoint} failed: {r.stderr} {r.stdout}")
    return json.loads(r.stdout)


def local_files():
    out = {}
    for p in sorted(LOCAL.rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            rel = p.relative_to(LOCAL).as_posix()
            out[rel] = p
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--message", default="docs: 同步课程蒸馏笔记")
    ap.add_argument("--batch", type=int, default=80)
    args = ap.parse_args()

    ref = gh("GET", f"{API}/git/ref/heads/{BRANCH}")
    commit_sha = ref["object"]["sha"]
    commit = gh("GET", f"{API}/git/commits/{commit_sha}")
    base_tree = commit["tree"]["sha"]
    tree = gh("GET", f"{API}/git/trees/{base_tree}?recursive=1")
    remote = {t["path"]: t["sha"] for t in tree["tree"] if t["type"] == "blob"}

    files = local_files()
    changed = {}
    for rel, p in files.items():
        raw = p.read_bytes()
        # GitHub blob sha = git hash-object
        blob_sha = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        if remote.get(rel) != blob_sha:
            changed[rel] = raw
    to_delete = [k for k in remote if k not in files]

    if not changed and not to_delete:
        print("[sync] nothing to push")
        return

    print(f"[sync] {len(changed)} changed/added, {len(to_delete)} deleted", flush=True)
    items = [{"path": k, "mode": "100644", "type": "blob"} for k in to_delete]
    # 分批上传 blob
    keys = list(changed.keys())
    for i in range(0, len(keys), args.batch):
        chunk = keys[i:i + args.batch]
        for rel in chunk:
            b = gh("POST", f"{API}/git/blobs",
                   {"content": base64.b64encode(changed[rel]).decode("ascii"),
                    "encoding": "base64"})
            items.append({"path": rel, "mode": "100644", "type": "blob", "sha": b["sha"]})
        print(f"[sync] uploaded {min(i+args.batch, len(keys))}/{len(keys)} blobs", flush=True)

    new_tree = gh("POST", f"{API}/git/trees", {"base_tree": base_tree, "tree": items})
    new_commit = gh("POST", f"{API}/git/commits",
                    {"message": args.message, "tree": new_tree["sha"],
                     "parents": [commit_sha]})
    gh("PATCH", f"{API}/git/refs/heads/{BRANCH}", {"sha": new_commit["sha"]})
    print(f"[sync] pushed commit {new_commit['sha'][:8]} -> https://github.com/{OWNER}/{REPO}",
          flush=True)


if __name__ == "__main__":
    main()
