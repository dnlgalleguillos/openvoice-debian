#!/usr/bin/env python3
"""
edge-tts (fluency) + OpenVoice V2 (the timbre of your own voice).

Usage (inside the OpenVoice folder, with the virtual environment activated):
    python edge_to_my_voice.py --ref my_voice.wav --text script.txt --out narration.wav

Useful options:
    --voice es-CL-LorenzoNeural  source edge-tts voice (pick one with the same
                                 gender as your reference voice)
    --tau 0.3                    conversion strength (0.1–0.5; lower = closer
                                 to your voice, but with more artifacts)
"""
import argparse
import asyncio
import os
import subprocess

import torch
import edge_tts
from openvoice import se_extractor
from openvoice.api import ToneColorConverter

CKPT = "checkpoints_v2/converter"
TMP = "tmp_openvoice"

# Spoken by the source voice once, to learn what it sounds like.
# Write it in the same language as your narration.
CALIBRATION_TEXT = (
    "Hola, este es un texto de calibración. Sirve para que el sistema aprenda "
    "cómo suena la voz de origen, con frases de distinto largo y entonación. "
    "¿Se entiende bien? Perfecto, entonces seguimos con el siguiente ejemplo."
)


def mp3_to_wav(mp3, wav):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3,
                    "-ac", "1", "-ar", "22050", wav], check=True)


async def edge(text, voice, wav, rate):
    mp3 = wav[:-4] + ".mp3"
    await edge_tts.Communicate(text, voice, rate=rate).save(mp3)
    mp3_to_wav(mp3, wav)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ref", required=True, help="clip of your voice (10-30 s)")
    p.add_argument("--text", required=True, help="script .txt (paragraphs separated by a blank line)")
    p.add_argument("--out", default="output.wav")
    p.add_argument("--voice", default="es-CL-CatalinaNeural")
    p.add_argument("--rate", default="+0%", help="edge-tts speaking rate, e.g. -5%% or +10%%")
    p.add_argument("--tau", type=float, default=0.3)
    p.add_argument("--pause", type=float, default=0.6, help="seconds of silence between paragraphs")
    args = p.parse_args()
    os.makedirs(TMP, exist_ok=True)

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    conv = ToneColorConverter(f"{CKPT}/config.json", device=device)
    conv.load_ckpt(f"{CKPT}/checkpoint.pth")

    # Embedding of your (target) voice, computed once and cached
    cache_tgt = os.path.join(TMP, "se_target_" + os.path.basename(args.ref) + ".pth")
    if os.path.exists(cache_tgt):
        se_target = torch.load(cache_tgt, map_location=device)
    else:
        print("Analyzing your reference voice...")
        se_target, _ = se_extractor.get_se(args.ref, conv, vad=True)
        torch.save(se_target, cache_tgt)

    # Embedding of the edge-tts (source) voice, also cached
    cache_src = os.path.join(TMP, f"se_source_{args.voice}.pth")
    if os.path.exists(cache_src):
        se_source = torch.load(cache_src, map_location=device)
    else:
        print(f"Analyzing source voice {args.voice}...")
        calib = os.path.join(TMP, f"calib_{args.voice}.wav")
        asyncio.run(edge(CALIBRATION_TEXT, args.voice, calib, args.rate))
        se_source, _ = se_extractor.get_se(calib, conv, vad=True)
        torch.save(se_source, cache_src)

    with open(args.text, encoding="utf-8") as f:
        paragraphs = [x.strip().replace("\n", " ") for x in f.read().split("\n\n") if x.strip()]

    outputs = []
    for i, paragraph in enumerate(paragraphs, 1):
        print(f"[{i}/{len(paragraphs)}] {paragraph[:60]}...")
        src = os.path.join(TMP, f"edge_{i:02d}.wav")
        asyncio.run(edge(paragraph, args.voice, src, args.rate))
        out = f"paragraph_{i:02d}.wav"
        conv.convert(audio_src_path=src, src_se=se_source, tgt_se=se_target,
                     output_path=out, tau=args.tau)
        outputs.append(out)

    # Join everything with pauses using ffmpeg
    silence = os.path.join(TMP, "silence.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=22050:cl=mono", "-t", str(args.pause), silence], check=True)
    playlist = os.path.join(TMP, "list.txt")
    with open(playlist, "w") as f:
        for j, s in enumerate(outputs):
            f.write(f"file '{os.path.abspath(s)}'\n")
            if j < len(outputs) - 1:
                f.write(f"file '{os.path.abspath(silence)}'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", playlist, "-ar", "22050", "-ac", "1", args.out], check=True)
    print(f"Done: {args.out}")


if __name__ == "__main__":
    main()
