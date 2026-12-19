#!/usr/bin/env python3
"""
Synthesize all interactive hotspot, system sub-tab, and Xuan product clips
into frontend/public/audio/global-tour/clips/<id>.mp3 and merge a "clips"
lookup map into manifest.json for zero-backend static playback on GitHub Pages.
"""

import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAPTERS_JSON = ROOT / "frontend" / "src" / "pages" / "tour" / "tourChapters.json"
TOUR_SCRIPT_TS = ROOT / "frontend" / "src" / "pages" / "tour" / "tourScript.ts"
OUT_DIR = ROOT / "frontend" / "public" / "audio" / "global-tour"
CLIPS_DIR = OUT_DIR / "clips"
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


def extract_extra_clips() -> dict[str, str]:
    clips: dict[str, str] = {}
    chapters = json.loads(CHAPTERS_JSON.read_text(encoding="utf-8"))
    for ch in chapters:
        for hs in ch.get("hotspots", []):
            clips[hs["id"]] = hs["liveSpeechText"]

    # Extract SYSTEM_PREVIEWS tab speeches & XUAN_HIGHLIGHT_PRODUCTS via TypeScript transpile
    node_code = f"""
const fs = require('fs');
const ts = require('{ROOT}/frontend/node_modules/typescript/lib/typescript.js');
const chapters = JSON.parse(fs.readFileSync('{CHAPTERS_JSON}', 'utf8'));
let src = fs.readFileSync('{TOUR_SCRIPT_TS}', 'utf8');
src = src.replace("import rawChapters from './tourChapters.json'", 'const rawChapters = ' + JSON.stringify(chapters) + ';');
const js = ts.transpileModule(src, {{ compilerOptions: {{ target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS }} }}).outputText;
const mod = {{ exports: {{}} }};
const fn = new Function('exports', 'module', js);
fn(mod.exports, mod);
const out = {{}};
for (const prod of mod.exports.XUAN_HIGHLIGHT_PRODUCTS || []) {{
  out['prod-' + prod.id] = `${{prod.family}}${{prod.name}}，型号 ${{prod.model}}。${{prod.intro}} 核心特性包括：${{prod.tags.join('、')}}。`;
}}
for (const spec of Object.values(mod.exports.SYSTEM_PREVIEWS || {{}})) {{
  for (const tab of spec.tabs || []) {{
    out[tab.id] = tab.liveSpeechText;
  }}
}}
console.log(JSON.stringify(out));
"""
    res = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, check=True)
    clips.update(json.loads(res.stdout.strip()))
    return clips


def synthesize_one(api_key: str, text: str) -> bytes:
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
    return bytes.fromhex(audio_hex)


def main():
    api_key = load_api_key()
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    clips = extract_extra_clips()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    clips_map: dict[str, str] = {}

    items = list(clips.items())
    for idx, (clip_id, text) in enumerate(items, 1):
        out_path = CLIPS_DIR / f"{clip_id}.mp3"
        clips_map[clip_id] = f"clips/{clip_id}.mp3"
        if out_path.exists() and out_path.stat().st_size > 1024:
            print(f"[{idx}/{len(items)}] Cached {clip_id}.mp3", flush=True)
            continue
        print(f"[{idx}/{len(items)}] Synthesizing {clip_id}...", flush=True)
        mp3 = synthesize_one(api_key, text)
        out_path.write_bytes(mp3)
        print(f"  -> {len(mp3)} bytes", flush=True)
        time.sleep(0.3)

    manifest["clips"] = clips_map
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE: {len(clips_map)} interactive clips registered in manifest.json")


if __name__ == "__main__":
    main()
