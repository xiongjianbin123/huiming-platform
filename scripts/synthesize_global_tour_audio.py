#!/usr/bin/env python3
"""
Synthesize studio-quality MP3 voice tracks for the 18 Global Tour chapters
using MiniMax t2a_v2 (speech-02-hd + Chinese_crisp_podcaster_nv1).
Generates frontend/public/audio/global-tour/GT-*.mp3 and manifest.json.
"""

import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAPTERS_JSON = ROOT / "frontend" / "src" / "pages" / "tour" / "tourChapters.json"
OUT_DIR = ROOT / "frontend" / "public" / "audio" / "global-tour"
ENV_LOCAL = ROOT / "backend" / ".env.local"
ENDPOINT = "https://api.minimaxi.com/v1/t2a_v2"
VOICE_ID = "Chinese_crisp_podcaster_nv1"
MODEL = "speech-02-hd"


def load_api_key() -> str:
    for line in ENV_LOCAL.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("MINIMAX_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("MINIMAX_API_KEY not found in backend/.env.local")


def synthesize_one(api_key: str, text: str) -> tuple[bytes, int]:
    payload = {
        "model": MODEL,
        "text": text,
        "stream": False,
        "voice_setting": {
            "voice_id": VOICE_ID,
            "speed": 1.04,
            "vol": 1.0,
            "pitch": 0,
        },
        "audio_setting": {
            "sample_rate": 32000,
            "bitrate": 128000,
            "format": "mp3",
            "channel": 1,
        },
    }
    proc = subprocess.run(
        [
            "curl",
            "-sS",
            "--max-time",
            "45",
            "-X",
            "POST",
            ENDPOINT,
            "-H",
            f"Authorization: Bearer {api_key}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(payload, ensure_ascii=False),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    resp = json.loads(proc.stdout)
    base_resp = resp.get("base_resp") or {}
    if base_resp.get("status_code") != 0:
        raise RuntimeError(f"MiniMax error: {base_resp}")
    audio_hex = (resp.get("data") or {}).get("audio") or ""
    if not audio_hex:
        raise RuntimeError("Empty audio payload returned by MiniMax")
    audio_ms = int((resp.get("extra_info") or {}).get("audio_length") or 0)
    return bytes.fromhex(audio_hex), audio_ms


def main():
    api_key = load_api_key()
    chapters = json.loads(CHAPTERS_JSON.read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    manifest_items = []
    total_ms = 0

    for idx, ch in enumerate(chapters):
        cid = ch["id"]
        out_mp3 = OUT_DIR / f"{cid}.mp3"
        print(f"[{idx+1}/{len(chapters)}] Synthesizing {cid} ({ch['name']})...", flush=True)
        mp3_bytes, duration_ms = synthesize_one(api_key, ch["narration"])
        out_mp3.write_bytes(mp3_bytes)
        total_ms += duration_ms
        manifest_items.append(
            {
                "id": cid,
                "order": ch["order"],
                "durationSeconds": round(duration_ms / 1000.0, 2),
                "bytes": len(mp3_bytes),
            }
        )
        print(f"  -> {len(mp3_bytes)} bytes, {duration_ms/1000.0:.2f}s", flush=True)
        time.sleep(0.35)

    manifest = {
        "voiceId": VOICE_ID,
        "model": MODEL,
        "chapterCount": len(manifest_items),
        "totalSeconds": round(total_ms / 1000.0, 2),
        "chapters": manifest_items,
    }
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"DONE: {len(manifest_items)} chapters, total duration = {total_ms/1000.0:.2f}s ({total_ms/60000.0:.2f} min)")


if __name__ == "__main__":
    main()
