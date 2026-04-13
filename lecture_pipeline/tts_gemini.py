"""Gemini native TTS → MP3 via ffmpeg (PCM/WAV intermediate)."""

from __future__ import annotations

import re
import subprocess
import tempfile
import wave
from pathlib import Path

from google import genai
from google.genai import types

from lecture_pipeline.ffmpeg_resolve import resolve_ffmpeg


def _require_ffmpeg() -> str:
    """Return ffmpeg path (system or imageio-ffmpeg bundle)."""
    return resolve_ffmpeg()


def _extract_inline_audio(response: object) -> tuple[bytes | None, str]:
    """Return (payload, kind) where kind is 'raw_pcm', 'wav', or 'mp3'."""
    cands = getattr(response, "candidates", None) or []
    if not cands:
        return None, ""
    content = getattr(cands[0], "content", None)
    parts = getattr(content, "parts", None) or []
    for part in parts:
        inline = getattr(part, "inline_data", None)
        if inline is None:
            continue
        mime = (getattr(inline, "mime_type", None) or "").lower()
        data = getattr(inline, "data", None)
        if not data:
            continue
        if isinstance(data, str):
            import base64

            raw = base64.b64decode(data)
        else:
            raw = data if isinstance(data, bytes) else bytes(data)
        if "mpeg" in mime or raw[:2] in (b"\xff\xfb", b"ID3"):
            return raw, "mp3"
        if "wav" in mime or raw[:4] == b"RIFF":
            return raw, "wav"
        return raw, "raw_pcm"
    return None, ""


def _write_wav(path: Path, pcm: bytes, *, rate: int = 24000, channels: int = 1) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)


def _pcm_to_mp3(ffmpeg: str, pcm_path: Path, out_mp3: Path, *, rate: int = 24000) -> None:
    # Interpret as raw s16le mono then encode MP3
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "s16le",
        "-ar",
        str(rate),
        "-ac",
        "1",
        "-i",
        str(pcm_path),
        "-codec:a",
        "libmp3lame",
        "-qscale:a",
        "4",
        str(out_mp3),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg pcm→mp3 failed: {p.stderr or p.stdout}")


def _wav_to_mp3(ffmpeg: str, wav_path: Path, out_mp3: Path) -> None:
    cmd = [ffmpeg, "-y", "-i", str(wav_path), "-codec:a", "libmp3lame", "-qscale:a", "4", str(out_mp3)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg wav→mp3 failed: {p.stderr or p.stdout}")


def _concat_mp3s(ffmpeg: str, parts: list[Path], out_mp3: Path) -> None:
    if len(parts) == 1:
        out_mp3.write_bytes(parts[0].read_bytes())
        return
    lst = out_mp3.parent / f"_concat_{out_mp3.stem}.txt"
    lines = "\n".join(f"file '{p.resolve()}'" for p in parts)
    lst.write_text(lines + "\n", encoding="utf-8")
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(lst),
        "-codec:a",
        "copy",
        str(out_mp3),
    ]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            cmd2 = [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(lst),
                "-codec:a",
                "libmp3lame",
                "-qscale:a",
                "4",
                str(out_mp3),
            ]
            p2 = subprocess.run(cmd2, capture_output=True, text=True)
            if p2.returncode != 0:
                raise RuntimeError(f"ffmpeg concat mp3 failed: {p2.stderr or p2.stdout}")
    finally:
        lst.unlink(missing_ok=True)


def _chunk_text(text: str, max_chars: int = 2800) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    paras = re.split(r"\n\n+", text)
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 2 <= max_chars:
            buf = f"{buf}\n\n{p}".strip() if buf else p
        else:
            if buf:
                chunks.append(buf)
            if len(p) <= max_chars:
                buf = p
            else:
                for i in range(0, len(p), max_chars):
                    chunks.append(p[i : i + max_chars])
                buf = ""
    if buf:
        chunks.append(buf)
    return chunks


def synthesize_narration_to_mp3(
    text: str,
    api_key: str,
    *,
    style_instruction: str,
    out_mp3: Path,
    tts_model: str = "gemini-2.5-flash-preview-tts",
) -> None:
    """Synthesize narration; merges chunked API calls into one MP3."""
    ffmpeg = _require_ffmpeg()
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=api_key)
    chunks = _chunk_text(text)
    tmp_parts: list[Path] = []

    with tempfile.TemporaryDirectory(prefix="lecture_tts_") as td:
        tdir = Path(td)
        for i, chunk in enumerate(chunks):
            prompt = (
                f"Read the following as a single continuous lecture narration. "
                f"Match this delivery style: {style_instruction}\n\n"
                f"Text to speak:\n{chunk}"
            )
            cfg = types.GenerateContentConfig(
                response_modalities=[types.Modality.AUDIO],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
                    )
                ),
            )
            resp = client.models.generate_content(
                model=tts_model,
                contents=prompt,
                config=cfg,
            )
            raw, kind = _extract_inline_audio(resp)
            if not raw:
                raise RuntimeError(
                    "Gemini TTS returned no inline audio. Check model availability and API key."
                )
            part_mp3 = tdir / f"part_{i:03d}.mp3"
            if kind == "mp3":
                part_mp3.write_bytes(raw)
            elif kind == "wav":
                wav_path = tdir / f"part_{i:03d}.wav"
                wav_path.write_bytes(raw)
                _wav_to_mp3(ffmpeg, wav_path, part_mp3)
            else:
                pcm_path = tdir / f"part_{i:03d}.raw"
                pcm_path.write_bytes(raw)
                _pcm_to_mp3(ffmpeg, pcm_path, part_mp3)
            tmp_parts.append(part_mp3)

        _concat_mp3s(ffmpeg, tmp_parts, out_mp3)
