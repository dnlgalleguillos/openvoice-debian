# Clonar mi voz en Debian (GNOME) con edge-tts + OpenVoice V2

Guía paso a paso de cómo generé narraciones largas en español con **mi propia voz**, en un PC con Debian 13 y **sin GPU** (solo CPU).

La idea combina dos herramientas gratuitas:

| Paso | Herramienta | Qué aporta |
|------|-------------|------------|
| 1 | [edge-tts](https://github.com/rany2/edge-tts) | Lee el guion con una voz neural de Microsoft (ej. `es-CL-CatalinaNeural`): buena fluidez, pausas y entonación. |
| 2 | [OpenVoice V2](https://github.com/myshell-ai/OpenVoice) | Cambia el **timbre** de ese audio por el de mi voz, usando un clip de referencia de ~30 s. |

Resultado: el ritmo de edge-tts con el color de voz propio.

```
guion.txt ──► edge-tts ──► audio "Catalina" ──► OpenVoice (tone color converter) ──► mi voz
                                                      ▲
                                    voz_ref.wav (30 s de mi voz)
```

## Ejemplo: antes y después

▶️ [Ver / escuchar el ejemplo](ejemplo/ejemplo_antes_despues.mp4) — primero la voz original de edge-tts (*Catalina*), luego la misma frase convertida al timbre de mi voz con OpenVoice V2 (`--tau 0.3`).

> Texto (fragmento de una narración real, ~6 s): *"Once riesgos de fatalidad... reunidos en un solo documento. ¡Bienvenidos!"*

---

## 1. Requisitos

- Debian 13 (probado en GNOME, kernel 6.12)
- ~3 GB libres en disco
- Conexión a internet (edge-tts usa el servicio en línea de Microsoft)
- Un clip de tu voz de **10–30 segundos**, limpio, sin música ni ruido (`voz_ref.wav`)

Paquetes del sistema:

```bash
sudo apt update
sudo apt install -y git ffmpeg unzip curl libsndfile1
```

Instalar [uv](https://docs.astral.sh/uv/) (gestor de Python rápido; permite usar Python 3.9 sin tocar el del sistema):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

> ¿Por qué Python 3.9? Debian 13 trae Python 3.13, pero OpenVoice fija versiones antiguas (`numpy==1.22.0`, `librosa==0.9.1`) que no se instalan en 3.13.

## 2. Clonar OpenVoice y crear el entorno

```bash
git clone https://github.com/myshell-ai/OpenVoice.git
cd OpenVoice
uv venv --python 3.9
source .venv/bin/activate
```

## 3. Instalar PyTorch (versión CPU)

Sin tarjeta NVIDIA, conviene la versión CPU (descarga mucho más liviana):

```bash
uv pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
```

## 4. Instalar OpenVoice

`requirements.txt` pide `faster-whisper==0.9.0`, que arrastra una versión vieja de `av` que **no compila** con el FFmpeg 7 de Debian 13. La solución es forzar versiones más nuevas con un archivo de overrides:

```bash
cat > overrides.txt << 'EOF'
faster-whisper>=1.0.0
av>=11
EOF

uv pip install -e . --override overrides.txt
uv pip install edge-tts
```

## 5. Descargar los checkpoints de OpenVoice V2

```bash
curl -LO https://myshell-public-repo-host.s3.amazonaws.com/openvoice/checkpoints_v2_0417.zip
unzip checkpoints_v2_0417.zip
```

Debe quedar la carpeta `checkpoints_v2/converter/` con `checkpoint.pth` y `config.json`.

## 6. Preparar los archivos

- **`voz_ref.wav`**: tu clip de referencia (yo usé uno de 30 s). Si lo tienes en mp3:
  ```bash
  ffmpeg -i mi_voz.mp3 -ac 1 -ar 22050 voz_ref.wav
  ```
- **`guion.txt`**: el texto a narrar. **Cada párrafo separado por una línea en blanco**; cada párrafo se genera por separado y luego se unen con una pausa.

Consejos para el guion (edge-tts no usa etiquetas de emoción):
- La expresión sale de la puntuación: `¿ ?`, `¡ !`, comas y `...` para pausas.
- Escribe siglas y números como se pronuncian: "erre efe uno", "dos mil veintiséis".

## 7. El script: `edge_a_mi_voz.py`

Copia [`edge_a_mi_voz.py`](edge_a_mi_voz.py) de este repositorio en la carpeta `OpenVoice`. Lo que hace:

1. Carga el *tone color converter* de OpenVoice V2.
2. Extrae la "huella" de tu voz desde `voz_ref.wav` (se guarda en caché en `tmp_openvoice/`).
3. Genera un texto de calibración con la voz de edge-tts y extrae también su huella (caché).
4. Por cada párrafo: edge-tts → wav → conversión al timbre de tu voz → `parrafo_XX.wav`.
5. Une todos los párrafos con silencios usando ffmpeg.

## 8. Generar el audio

```bash
source .venv/bin/activate
python edge_a_mi_voz.py --ref voz_ref.wav --texto guion.txt --salida narracion.wav
```

Opciones:

| Opción | Por defecto | Uso |
|--------|-------------|-----|
| `--voz` | `es-CL-CatalinaNeural` | Voz de origen. Usa una del **mismo género** que tu voz (ej. `es-CL-LorenzoNeural` para voz masculina). Lista completa: `edge-tts --list-voices \| grep es-` |
| `--rate` | `+0%` | Velocidad de habla, ej. `-5%` o `+10%` |
| `--tau` | `0.3` | Intensidad de la conversión (0.1–0.5). Más bajo = se parece más a tu voz, pero con más artefactos |
| `--pausa` | `0.6` | Segundos de silencio entre párrafos |

Salida: `parrafo_01.wav`, `parrafo_02.wav`, … (útiles para regrabar uno solo) y el archivo final unido.

> En CPU la primera ejecución tarda más (análisis de voces); las siguientes reutilizan la caché de `tmp_openvoice/`. Si cambias `voz_ref.wav` por otro archivo con el **mismo nombre**, borra `tmp_openvoice/se_destino_*.pth`.

## 9. Problemas que encontré

| Problema | Solución |
|----------|----------|
| `numpy==1.22.0` / `librosa` no instalan | Usar Python 3.9 con `uv venv --python 3.9` |
| Error compilando `av` al instalar OpenVoice | `--override overrides.txt` con `faster-whisper>=1.0.0` y `av>=11` |
| `uv pip install -e` falla | Falta el punto: `uv pip install -e .` |
| Descarga lenta de torch con CUDA | Usar el índice CPU: `--index-url https://download.pytorch.org/whl/cpu` |
| La voz suena "metálica" | Subir `--tau` (0.4–0.5) o usar un clip de referencia más limpio |
| No se parece a mi voz | Bajar `--tau`, y usar una voz de edge-tts del mismo género |

## 10. Uso responsable

Clona solo **tu propia voz** o la de alguien que te haya dado permiso explícito. Este repositorio no incluye mi clip de voz.

## Créditos

- [OpenVoice](https://github.com/myshell-ai/OpenVoice) — MyShell (licencia MIT)
- [edge-tts](https://github.com/rany2/edge-tts)
- Guía y script escritos con ayuda de [Claude Code](https://claude.com/claude-code)
