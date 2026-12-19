import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

router = APIRouter()

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_LOCAL_PATH = BACKEND_DIR / ".env.local"
CACHE_DIR = BACKEND_DIR / "data" / "tour_audio"
PRE_SYNTH_DIR = BACKEND_DIR.parent / "frontend" / "public" / "audio" / "global-tour"
MINIMAX_ENDPOINT = "https://api.minimaxi.com/v1/t2a_v2"
DEFAULT_VOICE_ID = "Chinese_crisp_podcaster_nv1"
DEFAULT_MODEL = "speech-02-hd"


def _read_env_local() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_LOCAL_PATH.exists():
        return values
    for raw_line in ENV_LOCAL_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _get_config() -> tuple[str, str, str]:
    local_env = _read_env_local()
    api_key = os.environ.get("MINIMAX_API_KEY") or local_env.get("MINIMAX_API_KEY", "")
    voice_id = os.environ.get("MINIMAX_VOICE_ID") or local_env.get("MINIMAX_VOICE_ID") or DEFAULT_VOICE_ID
    model = os.environ.get("MINIMAX_MODEL") or local_env.get("MINIMAX_MODEL") or DEFAULT_MODEL
    return api_key, voice_id, model


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1500)
    chapterId: Optional[str] = Field(default=None, max_length=32)
    speed: float = Field(default=1.0, ge=0.7, le=1.5)


@router.get("/status")
def tour_status():
    api_key, voice_id, model = _get_config()
    cached_chapters = 0
    if PRE_SYNTH_DIR.exists():
        cached_chapters = len(list(PRE_SYNTH_DIR.glob("GT-*.mp3")))
    return {
        "ready": bool(api_key) or cached_chapters > 0,
        "liveTtsEnabled": bool(api_key),
        "voiceId": voice_id,
        "model": model,
        "cachedChapters": cached_chapters,
    }


@router.post("/tts")
def synthesize_tour_tts(body: TtsRequest):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="语音文本不能为空")

    speed = max(0.7, min(1.5, float(body.speed)))

    # 1) Serve pre-synthesized chapter audio directly if chapterId matches and speed is nominal
    if body.chapterId and abs(speed - 1.0) < 0.01:
        safe_id = "".join(ch for ch in body.chapterId if ch.isalnum() or ch in ("-", "_"))
        pre_path = PRE_SYNTH_DIR / f"{safe_id}.mp3"
        if pre_path.exists() and pre_path.stat().st_size > 1024:
            return Response(
                content=pre_path.read_bytes(),
                media_type="audio/mpeg",
                headers={
                    "X-Tour-Audio-Source": "pre-synthesized",
                    "X-Tour-Voice": DEFAULT_VOICE_ID,
                    "Cache-Control": "public, max-age=86400",
                },
            )

    api_key, voice_id, model = _get_config()
    if not api_key:
        raise HTTPException(status_code=503, detail="未配置 MiniMax 语音 API-Key")

    # 2) Disk cache check for live interactive hotspot queries
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{model}|{voice_id}|{speed:.2f}|{text}".encode("utf-8")).hexdigest()
    cache_path = CACHE_DIR / f"{digest}.mp3"
    if cache_path.exists() and cache_path.stat().st_size > 1024:
        return Response(
            content=cache_path.read_bytes(),
            media_type="audio/mpeg",
            headers={
                "X-Tour-Audio-Source": "cache",
                "X-Tour-Voice": voice_id,
                "Cache-Control": "public, max-age=86400",
            },
        )

    # 3) Live call to MiniMax t2a_v2 using native curl (avoids macOS Python SSL chain error)
    payload = {
        "model": model,
        "text": text,
        "stream": False,
        "voice_setting": {
            "voice_id": voice_id,
            "speed": speed,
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

    try:
        proc = subprocess.run(
            [
                "curl",
                "-sS",
                "--max-time",
                "30",
                "-X",
                "POST",
                MINIMAX_ENDPOINT,
                "-H",
                f"Authorization: Bearer {api_key}",
                "-H",
                "Content-Type: application/json",
                "-d",
                json.dumps(payload, ensure_ascii=False),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"语音服务调用失败: {exc}") from exc

    if proc.returncode != 0 or not proc.stdout.strip():
        raise HTTPException(
            status_code=502,
            detail=f"MiniMax 网络请求异常: {proc.stderr.strip() or 'empty response'}",
        )

    try:
        resp_json = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="MiniMax 返回非 JSON 响应") from exc

    base_resp = resp_json.get("base_resp") or {}
    if base_resp.get("status_code") != 0:
        raise HTTPException(
            status_code=502,
            detail=f"MiniMax 语音合成失败: {base_resp.get('status_msg', 'unknown error')}",
        )

    audio_hex = (resp_json.get("data") or {}).get("audio") or ""
    if not audio_hex:
        raise HTTPException(status_code=502, detail="MiniMax 返回音频数据为空")

    try:
        mp3_bytes = bytes.fromhex(audio_hex)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="MiniMax 音频 hex 解码失败") from exc

    cache_path.write_bytes(mp3_bytes)
    return Response(
        content=mp3_bytes,
        media_type="audio/mpeg",
        headers={
            "X-Tour-Audio-Source": "minimax-live",
            "X-Tour-Voice": voice_id,
            "Cache-Control": "public, max-age=86400",
        },
    )
