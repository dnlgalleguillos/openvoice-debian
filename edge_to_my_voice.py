#!/usr/bin/env python3
"""
edge-tts (fluency) + OpenVoice V2 (the timbre of your reference voice).

Usage (inside the OpenVoice folder, with the virtual environment activated):
    python edge_to_my_voice.py --ref my_voice.wav --text script.txt --out module1.wav

Output (one folder per --out name):
    outputs/module1/module1.wav            full narration
    outputs/module1/blocks/block_01.wav    each block on its own
    outputs/module1/script_used.txt        copy of the script it was made from

Script format:
    [Slide 1]  (--rate=-3% --pitch=+2Hz)
    Text for this slide...

    [Slide 2]
    Text for this slide...

  - The "[...]" line is NOT read aloud: it only marks the block. If it has
    --rate / --pitch, they are applied to that block.
  - If the script has any "[...]" blocks, every block without one (notes,
    titles) is skipped.
  - A standalone "..." between sentences (". ... ") becomes a real pause of
    --short-pause seconds. A "..." attached to a word ("risks...") is left
    as is, so edge-tts makes its own suspense pause.

Useful options:
    --voice es-CL-CatalinaNeural  source edge-tts voice
    --tau 0.3                     conversion strength (0.1–0.5)
    --no-clone                    use the edge-tts voice as is, without
                                  OpenVoice (the most fluent result)
"""
import argparse
import asyncio
import os
import re
import shutil
import subprocess

TMP = "tmp_openvoice"
CKPT = "checkpoints_v2/converter"
SR = "22050"

# Spoken by the source voice once, to learn what it sounds like.
# Write it in the same language as your narration.
CALIBRATION_TEXT = (
    "Hola, este es un texto de calibración. Sirve para que el sistema aprenda "
    "cómo suena la voz de origen, con frases de distinto largo y entonación. "
    "¿Se entiende bien? Perfecto, entonces seguimos con el siguiente ejemplo."
)

RE_HEADER = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")
RE_RATE = re.compile(r"--rate[=\s]+([+-]?\d+%)")
RE_PITCH = re.compile(r"--pitch[=\s]+([+-]?\d+Hz)")
# standalone "..." right after the end of a sentence: ". ... ", "? ... "
RE_PAUSE = re.compile(r"(?<=[.!?:;,])\s+\.\.\.(?:\s+|$)")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def read_script(path, rate, pitch):
    """Return [(name, text, rate, pitch)] without headers or notes."""
    with open(path, encoding="utf-8") as f:
        blocks = [b.strip() for b in re.split(r"\n\s*\n", f.read()) if b.strip()]
    has_headers = any(RE_HEADER.match(b.splitlines()[0]) for b in blocks)
    result = []
    for b in blocks:
        lines = b.splitlines()
        m = RE_HEADER.match(lines[0])
        if m:
            opts = m.group(2)
            r = RE_RATE.search(opts)
            p = RE_PITCH.search(opts)
            text = " ".join(l.strip() for l in lines[1:])
            result.append((m.group(1), text, r.group(1) if r else rate,
                           p.group(1) if p else pitch))
        elif not has_headers:
            result.append((None, " ".join(l.strip() for l in lines), rate, pitch))
        else:
            print(f"(skipped, not a [block]: {lines[0][:50]}...)")
    return [x for x in result if x[1].strip()]


async def edge_to_wav(text, voice, wav, rate, pitch):
    import edge_tts
    mp3 = wav[:-4] + ".mp3"
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(mp3)
    ffmpeg("-i", mp3, "-ac", "1", "-ar", SR, "-c:a", "pcm_s16le", wav)


def silence(sec):
    path = os.path.join(TMP, f"silence_{sec:.2f}.wav")
    if not os.path.exists(path):
        ffmpeg("-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=mono", "-t", str(sec),
               "-c:a", "pcm_s16le", path)
    return path


def join(parts, out):
    playlist = out + ".list.txt"
    with open(playlist, "w") as f:
        for p in parts:
            f.write(f"file '{os.path.abspath(p)}'\n")
    ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-ar", SR, "-ac", "1",
           "-c:a", "pcm_s16le", out)
    os.remove(playlist)


def block_edge(i, text, voice, rate, pitch, short_pause):
    """Generate one block with edge-tts, sentence group by sentence group, with real pauses."""
    pieces = [s.strip() for s in RE_PAUSE.split(text) if s.strip()]
    parts = []
    for k, piece in enumerate(pieces):
        wav = os.path.join(TMP, f"edge_{i:02d}_{k:02d}.wav")
        asyncio.run(edge_to_wav(piece, voice, wav, rate, pitch))
        if parts:
            parts.append(silence(short_pause))
        parts.append(wav)
    out = os.path.join(TMP, f"edge_{i:02d}.wav")
    join(parts, out)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ref", help="clip of the voice to clone (10-30 s)")
    p.add_argument("--text", required=True, help="script .txt")
    p.add_argument("--out", default="output.wav")
    p.add_argument("--voice", default="es-CL-CatalinaNeural")
    p.add_argument("--rate", default="+0%", help="default speaking rate, e.g. -5%% or +10%%")
    p.add_argument("--pitch", default="+0Hz", help="default pitch, e.g. +2Hz")
    p.add_argument("--tau", type=float, default=0.3)
    p.add_argument("--pause", type=float, default=0.8, help="silence between blocks (s)")
    p.add_argument("--short-pause", type=float, default=0.35, help='pause for a standalone "..." (s)')
    p.add_argument("--no-clone", action="store_true", help="skip OpenVoice")
    p.add_argument("--folder", default="outputs", help="where results are saved")
    args = p.parse_args()
    if not args.no_clone and not args.ref:
        p.error("--ref is required (or use --no-clone)")
    os.makedirs(TMP, exist_ok=True)

    # Everything from this run goes to outputs/<name>/
    name_out = os.path.splitext(os.path.basename(args.out))[0]
    dest = os.path.join(args.folder, name_out)
    blocks_dir = os.path.join(dest, "blocks")
    os.makedirs(blocks_dir, exist_ok=True)
    final = os.path.join(dest, os.path.basename(args.out))
    shutil.copy(args.text, os.path.join(dest, "script_used.txt"))

    blocks = read_script(args.text, args.rate, args.pitch)
    print(f"{len(blocks)} blocks to narrate")

    if not args.no_clone:
        import torch
        from openvoice import se_extractor
        from openvoice.api import ToneColorConverter
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        conv = ToneColorConverter(f"{CKPT}/config.json", device=device)
        conv.load_ckpt(f"{CKPT}/checkpoint.pth")

        # Embedding of the target voice, computed once and cached
        cache_tgt = os.path.join(TMP, "se_target_" + os.path.basename(args.ref) + ".pth")
        if os.path.exists(cache_tgt):
            se_target = torch.load(cache_tgt, map_location=device)
        else:
            print("Analyzing the reference voice...")
            se_target, _ = se_extractor.get_se(args.ref, conv, vad=True)
            torch.save(se_target, cache_tgt)

        # Embedding of the edge-tts (source) voice, also cached
        cache_src = os.path.join(TMP, f"se_source_{args.voice}.pth")
        if os.path.exists(cache_src):
            se_source = torch.load(cache_src, map_location=device)
        else:
            print(f"Analyzing source voice {args.voice}...")
            calib = os.path.join(TMP, f"calib_{args.voice}.wav")
            asyncio.run(edge_to_wav(CALIBRATION_TEXT, args.voice, calib, "+0%", "+0Hz"))
            se_source, _ = se_extractor.get_se(calib, conv, vad=True)
            torch.save(se_source, cache_src)

    outputs = []
    for i, (name, text, rate, pitch) in enumerate(blocks, 1):
        print(f"[{i}/{len(blocks)}] {name or ''} (rate {rate}, pitch {pitch}) {text[:50]}...")
        src = block_edge(i, text, args.voice, rate, pitch, args.short_pause)
        out = os.path.join(blocks_dir, f"block_{i:02d}.wav")
        if args.no_clone:
            ffmpeg("-i", src, "-c:a", "pcm_s16le", out)
        else:
            conv.convert(audio_src_path=src, src_se=se_source, tgt_se=se_target,
                         output_path=out, tau=args.tau)
        outputs.append(out)

    parts = []
    for j, s in enumerate(outputs):
        if j:
            parts.append(silence(args.pause))
        parts.append(s)
    join(parts, final)
    print(f"Done: {final}")
    print(f"Single blocks in: {blocks_dir}/")


if __name__ == "__main__":
    main()
