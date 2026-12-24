#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频知识蒸馏流水线：
1) 音频轨 -> ffmpeg 抽 16kHz mono wav -> faster-whisper(CUDA) 中文转写（带时间戳）
2) 画面轨 -> OpenCV 场景变化检测抽关键帧 -> 联系表 contact sheet
输出：transcript.md（完整带时间戳讲稿）+ keyframes/*.jpg + contact_sheet.jpg
"""
import argparse
import os

# 注入 Anaconda 自带的 cuBLAS 12，让 CTranslate2 能使用 RTX 4060
_CUBLAS_DIR = r"D:/Anaconda/Lib/site-packages/torch/lib"
if os.path.isdir(_CUBLAS_DIR):
    os.environ["PATH"] = _CUBLAS_DIR + os.pathsep + os.environ.get("PATH", "")

import cv2
import numpy as np
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

import imageio_ffmpeg
from faster_whisper import WhisperModel

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
MODEL_CACHE = {}

# 全局模型缓存，避免每个视频重复加载
def get_model(size="small"):
    if size not in MODEL_CACHE:
        print(f"[model] loading faster-whisper-{size} on cuda/float16 ...", flush=True)
        MODEL_CACHE[size] = WhisperModel(size, device="cuda", compute_type="float16")
    return MODEL_CACHE[size]


def extract_audio(video_path: Path):
    """直接解码为 16kHz mono float32 PCM，绕开 av 库版本兼容问题"""
    cmd = [FFMPEG, "-loglevel", "error", "-i", str(video_path),
           "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg extract_audio failed: {r.stderr.decode('utf-8', 'replace')}")
    return np.frombuffer(r.stdout, dtype="<f4").copy()


def transcribe(audio: np.ndarray, size="small", language="zh", beam_size=5):
    model = get_model(size)
    segments, info = model.transcribe(
        audio, language=language, beam_size=beam_size,
        vad_filter=True, vad_parameters=dict(min_silence_duration_ms=500),
        initial_prompt="以下是技术课程讲解，涉及 C++、操作系统、TCP/IP 网络协议、数据结构与算法、代码实现。"
    )
    segs = []
    for s in segments:
        segs.append({"start": round(s.start, 2), "end": round(s.end, 2),
                     "text": s.text.strip()})
    return {"language": info.language, "duration": info.duration, "segments": segs}


def fmt_ts(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def write_transcript(result, out_path: Path, title: str, video_name: str):
    lines = [f"# 逐句转写：{title}", "", f"- 源文件：`{video_name}`",
             f"- 时长：{fmt_ts(result['duration'])}（{result['duration']:.1f}s）",
             f"- 识别语言：{result['language']}", ""]
    prev_block = -1
    for s in result["segments"]:
        block = int(s["start"] // 60)
        if block != prev_block:
            lines.append(f"## [{fmt_ts(s['start'])}]")
            lines.append("")
            prev_block = block
        lines.append(f"[{fmt_ts(s['start'])} → {fmt_ts(s['end'])}] {s['text']}")
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def extract_keyframes(video_path: Path, out_dir: Path, min_interval=15.0,
                      diff_thresh=18.0, max_frames=24, max_side=960):
    """场景变化抽帧：相似画面跳过，保证关键信息不遗漏"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total / fps if fps else 0
    # 采样间隔 1 秒做差分判断
    step = max(1, int(fps))
    small_w, small_h = 160, 90
    prev_gray = None
    last_saved = -min_interval
    frames = []
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step != 0:
            idx += 1
            continue
        t = idx / fps
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (small_w, small_h))
        if prev_gray is None:
            diff = 255.0
        else:
            diff = float(cv2.absdiff(gray, prev_gray).mean())
        prev_gray = gray
        if (t - last_saved >= min_interval and diff >= diff_thresh) or (t == 0):
            # 保存关键帧
            h, w = frame.shape[:2]
            if max(w, h) > max_side:
                scale = max_side / max(w, h)
                frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
            fp = out_dir / f"kf_{t:07.1f}s.jpg"
            cv2.imwrite(str(fp), frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
            frames.append((t, fp))
            last_saved = t
            if len(frames) >= max_frames:
                break
        idx += 1
    cap.release()
    return duration, frames


def make_contact_sheet(frames, out_path: Path, cols=3, thumb_w=480):
    if not frames:
        return
    thumbs = []
    for t, fp in frames:
        im = Image.open(fp).convert("RGB")
        ratio = thumb_w / im.width
        im = im.resize((thumb_w, int(im.height * ratio)))
        thumbs.append((t, im))
    thumb_h = max(im.height for _, im in thumbs)
    label_h = 28
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (cols * thumb_w, rows * (thumb_h + label_h)), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)
    for i, (t, im) in enumerate(thumbs):
        r, c = divmod(i, cols)
        x, y = c * thumb_w, r * (thumb_h + label_h)
        sheet.paste(im, (x, y + label_h))
        draw.rectangle([x, y, x + thumb_w, y + label_h], fill=(30, 30, 30))
        draw.text((x + 8, y + 6), f"[{fmt_ts(t)}]", fill=(255, 255, 255))
    sheet.save(out_path, quality=85)


def process(video_path: Path, work_dir: Path, size="small", skip_keyframes=False):
    t0 = time.time()
    work_dir.mkdir(parents=True, exist_ok=True)
    title = video_path.stem
    audio = extract_audio(video_path)
    result = transcribe(audio, size=size)
    write_transcript(result, work_dir / "transcript.md", title, video_path.name)
    (work_dir / "transcript.json").write_text(
        json.dumps({"title": title, "source": str(video_path), **result},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    kf_dir = work_dir / "keyframes"
    duration, frames = ([], []) if skip_keyframes else extract_keyframes(video_path, kf_dir)
    if frames:
        make_contact_sheet(frames, work_dir / "contact_sheet.jpg")
    print(f"[done] {title}: {result['duration']:.0f}s, {len(result['segments'])} segs, "
          f"{len(frames)} keyframes, {time.time()-t0:.1f}s", flush=True)
    return result, frames


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("work_dir")
    ap.add_argument("--size", default="small")
    ap.add_argument("--skip-keyframes", action="store_true")
    args = ap.parse_args()
    process(Path(args.video), Path(args.work_dir), args.size, args.skip_keyframes)
