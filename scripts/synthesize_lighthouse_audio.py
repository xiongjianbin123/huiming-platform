#!/usr/bin/env python3
"""
Synthesize MiniMax voice clips for the Lighthouse Transparent Manufacturing Center (/lighthouse)
into frontend/public/audio/lighthouse/<id>.mp3 + manifest.json.
"""

import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_TS = ROOT / "frontend" / "src" / "pages" / "lighthouse" / "lighthouseData.ts"
OUT_DIR = ROOT / "frontend" / "public" / "audio" / "lighthouse"
MANIFEST_PATH = OUT_DIR / "manifest.json"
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


def extract_clips() -> dict[str, str]:
    node_code = f"""
const fs = require('fs');
const ts = require('{ROOT}/frontend/node_modules/typescript/lib/typescript.js');
const src = fs.readFileSync('{DATA_TS}', 'utf8');
const js = ts.transpileModule(src, {{ compilerOptions: {{ target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS }} }}).outputText;
const mod = {{ exports: {{}} }};
const fn = new Function('exports', 'module', js);
fn(mod.exports, mod);
const out = {{}};
const exec = mod.exports.EXECUTIVE_BRIEF_CLIP;
if (exec) out[exec.id] = exec.voiceText;
for (const prod of mod.exports.GOLDEN_THREAD_PRODUCTS || []) {{
  for (const st of prod.stages || []) {{
    if (!out[st.id]) out[st.id] = st.voiceText;
  }}
}}
for (const drill of mod.exports.FAILURE_DRILLS || []) {{
  out[drill.id] = drill.voiceText;
}}
for (const preset of mod.exports.HOST_XRAY_PRESETS || []) {{
  out[preset.id] = preset.voiceText;
}}
console.log(JSON.stringify(out));
"""
    res = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, check=True)
    return json.loads(res.stdout.strip())


def synthesize_one(api_key: str, text: str) -> tuple[bytes, int]:
    payload = {
        "model": MODEL,
        "text": text,
        "stream": False,
        "voice_setting": {
            "voice_id": VOICE_ID,
            "speed": 1.05,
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
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    clips = extract_clips()
    manifest_clips: dict[str, dict] = {}
    items = list(clips.items())

    for idx, (clip_id, text) in enumerate(items, 1):
        out_path = OUT_DIR / f"{clip_id}.mp3"
        if out_path.exists() and out_path.stat().st_size > 1024:
            manifest_clips[clip_id] = {"file": f"{clip_id}.mp3", "bytes": out_path.stat().st_size}
            print(f"[{idx}/{len(items)}] Cached {clip_id}.mp3", flush=True)
            continue
        print(f"[{idx}/{len(items)}] Synthesizing {clip_id}...", flush=True)
        mp3, ms = synthesize_one(api_key, text)
        out_path.write_bytes(mp3)
        manifest_clips[clip_id] = {"file": f"{clip_id}.mp3", "bytes": len(mp3), "durationSeconds": round(ms / 1000.0, 2)}
        print(f"  -> {len(mp3)} bytes, {ms/1000.0:.2f}s", flush=True)
        time.sleep(0.3)

    manifest = {
        "voiceId": VOICE_ID,
        "model": MODEL,
        "clipCount": len(manifest_clips),
        "clips": manifest_clips,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE: {len(manifest_clips)} Lighthouse voice clips registered.")


if __name__ == "__main__":
    main()
