"""Turn a recording from run.py --film into an mp4, uncut and at the real speed.

    python film_to_mp4.py                 the newest recording
    python film_to_mp4.py film/20261230_140000
"""
import glob
import json
import os
import sys

import cv2
import numpy as np


def convert(folder, fps=15):
    rows = [json.loads(x) for x in open(os.path.join(folder, "log.jsonl")) if x.endswith("\n")]
    rows = [r for r in rows if "at" in r]
    if not rows:
        raise SystemExit("That recording is empty.")
    out, writer, n = os.path.join(folder, "eye.mp4"), None, 0
    with open(os.path.join(folder, "eye.mjpeg"), "rb") as f:
        for i, r in enumerate(rows):
            f.seek(r["at"])
            img = cv2.imdecode(np.frombuffer(f.read(r["size"]), np.uint8), 1)
            if img is None:
                continue
            img = img[:img.shape[0] // 2 * 2, :img.shape[1] // 2 * 2]
            writer = writer or cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*"mp4v"), fps, (img.shape[1], img.shape[0]))
            end = rows[i + 1]["clock"] if i + 1 < len(rows) else r["clock"] + 1 / fps
            while n / fps < end - rows[0]["clock"]:       # hold each picture for as long as it really lasted
                writer.write(img)
                n += 1
    writer.release()
    return out, n / fps


if __name__ == "__main__":
    found = sys.argv[1:] or sorted(glob.glob("film/*/"))[-1:]
    if not found:
        raise SystemExit("No recordings yet. Make one with: python run.py --film")
    path, seconds = convert(found[0])
    print(f"Saved {path}, {seconds:.0f} seconds")
