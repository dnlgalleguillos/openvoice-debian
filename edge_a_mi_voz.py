#!/usr/bin/env python3
"""
edge-tts (fluidez) + OpenVoice V2 (timbre de tu voz de ElevenLabs).

Uso (dentro de la carpeta OpenVoice, con el entorno activado):
    python edge_a_mi_voz.py --ref voz_ref.wav --texto guion.txt --salida ejemplo.wav

Opciones útiles:
    --voz es-CL-LorenzoNeural   voz de edge-tts de origen (usa una del mismo
                                género que tu voz de ElevenLabs)
    --tau 0.3                   intensidad de la conversión (0.1–0.5; más bajo
                                = se parece más a tu voz pero con más artefactos)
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

TEXTO_CALIBRACION = (
    "Hola, este es un texto de calibración. Sirve para que el sistema aprenda "
    "cómo suena la voz de origen, con frases de distinto largo y entonación. "
    "¿Se entiende bien? Perfecto, entonces seguimos con el siguiente ejemplo."
)


def mp3_a_wav(mp3, wav):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3,
                    "-ac", "1", "-ar", "22050", wav], check=True)


async def edge(texto, voz, wav, rate):
    mp3 = wav[:-4] + ".mp3"
    await edge_tts.Communicate(texto, voz, rate=rate).save(mp3)
    mp3_a_wav(mp3, wav)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ref", required=True, help="clip de tu voz de ElevenLabs (10-30 s)")
    p.add_argument("--texto", required=True, help="guion .txt (párrafos separados por línea en blanco)")
    p.add_argument("--salida", default="salida.wav")
    p.add_argument("--voz", default="es-CL-CatalinaNeural")
    p.add_argument("--rate", default="+0%", help="velocidad de edge-tts, ej. -5%% o +10%%")
    p.add_argument("--tau", type=float, default=0.3)
    p.add_argument("--pausa", type=float, default=0.6)
    args = p.parse_args()
    os.makedirs(TMP, exist_ok=True)

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    conv = ToneColorConverter(f"{CKPT}/config.json", device=device)
    conv.load_ckpt(f"{CKPT}/checkpoint.pth")

    # Huella de tu voz destino (se calcula una vez y se guarda)
    cache_dest = os.path.join(TMP, "se_destino_" + os.path.basename(args.ref) + ".pth")
    if os.path.exists(cache_dest):
        se_destino = torch.load(cache_dest, map_location=device)
    else:
        print("Analizando tu voz de referencia...")
        se_destino, _ = se_extractor.get_se(args.ref, conv, vad=True)
        torch.save(se_destino, cache_dest)

    # Huella de la voz de edge-tts (también se guarda)
    cache_orig = os.path.join(TMP, f"se_origen_{args.voz}.pth")
    if os.path.exists(cache_orig):
        se_origen = torch.load(cache_orig, map_location=device)
    else:
        print(f"Analizando la voz de origen {args.voz}...")
        calib = os.path.join(TMP, f"calib_{args.voz}.wav")
        asyncio.run(edge(TEXTO_CALIBRACION, args.voz, calib, args.rate))
        se_origen, _ = se_extractor.get_se(calib, conv, vad=True)
        torch.save(se_origen, cache_orig)

    with open(args.texto, encoding="utf-8") as f:
        parrafos = [x.strip().replace("\n", " ") for x in f.read().split("\n\n") if x.strip()]

    salidas = []
    for i, parrafo in enumerate(parrafos, 1):
        print(f"[{i}/{len(parrafos)}] {parrafo[:60]}...")
        src = os.path.join(TMP, f"edge_{i:02d}.wav")
        asyncio.run(edge(parrafo, args.voz, src, args.rate))
        out = f"parrafo_{i:02d}.wav"
        conv.convert(audio_src_path=src, src_se=se_origen, tgt_se=se_destino,
                     output_path=out, tau=args.tau)
        salidas.append(out)

    # Unir con pausas usando ffmpeg
    silencio = os.path.join(TMP, "silencio.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=22050:cl=mono", "-t", str(args.pausa), silencio], check=True)
    lista = os.path.join(TMP, "lista.txt")
    with open(lista, "w") as f:
        for j, s in enumerate(salidas):
            f.write(f"file '{os.path.abspath(s)}'\n")
            if j < len(salidas) - 1:
                f.write(f"file '{os.path.abspath(silencio)}'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", lista, "-ar", "22050", "-ac", "1", args.salida], check=True)
    print(f"Listo: {args.salida}")


if __name__ == "__main__":
    main()
