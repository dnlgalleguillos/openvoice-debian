# Clone your own voice on Debian (GNOME) with edge-tts + OpenVoice V2

A step-by-step guide to how I generated long Spanish narrations in **my own voice** on a Debian 13 PC with **no GPU** (CPU only).

The approach combines two free tools:

| Step | Tool | What it does |
|------|------|--------------|
| 1 | [edge-tts](https://github.com/rany2/edge-tts) | Reads the script with a Microsoft neural voice (e.g. `es-CL-CatalinaNeural`): natural pacing, pauses and intonation. |
| 2 | [OpenVoice V2](https://github.com/myshell-ai/OpenVoice) | Swaps the **timbre** of that audio for your voice, using a ~30 s reference clip. |

Result: edge-tts rhythm with your own voice color.

```
script.txt ──► edge-tts ──► "Catalina" audio ──► OpenVoice (tone color converter) ──► your voice
                                                        ▲
                                         my_voice.wav (30 s of your voice)
```

## Example: before and after

▶️ [Watch / listen to the example](example/before_after.mp4): first the original edge-tts voice (*Catalina*), then the same sentence converted to my voice's timbre with OpenVoice V2 (`--tau 0.3`).

> Text (a ~6 s excerpt from a real narration, in Spanish): *"Once riesgos de fatalidad... reunidos en un solo documento. ¡Bienvenidos!"* ("Eleven fatality risks... gathered in a single document. Welcome!")

---

## 1. Requirements

- Debian 13 (tested on GNOME, kernel 6.12)
- ~3 GB of free disk space
- Internet connection (edge-tts uses Microsoft's online service)
- A **10–30 second** clip of your voice: clean, no music or background noise (`my_voice.wav`)

System packages:

```bash
sudo apt update
sudo apt install -y git ffmpeg unzip curl libsndfile1
```

Install [uv](https://docs.astral.sh/uv/) (a fast Python manager that lets you use Python 3.9 without touching the system Python):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

> Why Python 3.9? Debian 13 ships Python 3.13, but OpenVoice pins old versions (`numpy==1.22.0`, `librosa==0.9.1`) that don't install on 3.13.

## 2. Clone OpenVoice and create the environment

```bash
git clone https://github.com/myshell-ai/OpenVoice.git
cd OpenVoice
uv venv --python 3.9
source .venv/bin/activate
```

## 3. Install PyTorch (CPU build)

Without an NVIDIA card, the CPU build is the way to go (a much smaller download):

```bash
uv pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
```

## 4. Install OpenVoice

`requirements.txt` asks for `faster-whisper==0.9.0`, which pulls in an old version of `av` that **fails to build** against Debian 13's FFmpeg 7. The fix is to force newer versions with an overrides file (also included in this repo as [`overrides.txt`](overrides.txt)):

```bash
cat > overrides.txt << 'EOF'
faster-whisper>=1.0.0
av>=11
EOF

uv pip install -e . --override overrides.txt
uv pip install edge-tts
```

## 5. Download the OpenVoice V2 checkpoints

```bash
curl -LO https://myshell-public-repo-host.s3.amazonaws.com/openvoice/checkpoints_v2_0417.zip
unzip checkpoints_v2_0417.zip
```

You should end up with `checkpoints_v2/converter/` containing `checkpoint.pth` and `config.json`.

## 6. Prepare your files

- **`my_voice.wav`**: your reference clip (I used a 30 s one). If it's an mp3:
  ```bash
  ffmpeg -i my_voice.mp3 -ac 1 -ar 22050 my_voice.wav
  ```
- **`script.txt`**: the text to narrate, split into blocks (e.g. one per slide) separated by a blank line. Each block can start with a `[...]` header that is **not read aloud** and can carry its own `--rate` / `--pitch`:

  ```text
  Notes for myself: this block has no [header], so it is skipped.

  [Slide 1]  (--rate=-3% --pitch=+2Hz)
  Once riesgos de fatalidad... reunidos en un solo documento. ... ¡Bienvenidos!

  [Slide 2]
  ¿Qué es el portafolio? ... Codelco reunió sus estándares en un único documento.
  ```

  If the script has no `[...]` headers at all, every block is read.

Script tips (edge-tts has no emotion tags):
- Expression comes from punctuation: `¿ ?`, `¡ !`, commas, and `...`.
- A **standalone** `...` between sentences (`. ... `) becomes a real pause (`--short-pause`, 0.35 s). A `...` attached to a word (`fatalidad...`) is left to edge-tts as a suspense pause.
- Write acronyms and numbers the way they're spoken, e.g. "erre efe uno" instead of "RF1", "dos mil veintiséis" instead of "2026".

## 7. The script: `edge_to_my_voice.py`

Copy [`edge_to_my_voice.py`](edge_to_my_voice.py) from this repo into the `OpenVoice` folder. What it does:

1. Reads the script: skips notes, takes `--rate` / `--pitch` from each `[...]` header, and turns standalone `...` into real pauses.
2. Loads the OpenVoice V2 *tone color converter*.
3. Extracts the "fingerprint" (speaker embedding) of your voice from `my_voice.wav`, cached in `tmp_openvoice/`.
4. Speaks a calibration text with the edge-tts voice and extracts its fingerprint too (also cached).
5. For each block: edge-tts → wav → conversion to your voice's timbre → `blocks/block_XX.wav`.
6. Joins all blocks with silences using ffmpeg into `outputs/<name>/<name>.wav`.

With `--no-clone`, steps 2–4 and the conversion are skipped: you get the edge-tts voice as is.

## 8. Generate the audio

```bash
source .venv/bin/activate
python edge_to_my_voice.py --ref my_voice.wav --text script.txt --out module1.wav
```

Options:

| Option | Default | Use |
|--------|---------|-----|
| `--voice` | `es-CL-CatalinaNeural` | Source voice. Pick one with the **same gender** as your voice (e.g. `es-CL-LorenzoNeural` for a male voice). Full list: `edge-tts --list-voices` |
| `--rate` | `+0%` | Default speaking rate, e.g. `-5%` or `+10%` (a block's header overrides it) |
| `--pitch` | `+0Hz` | Default pitch, e.g. `+2Hz` (a block's header overrides it) |
| `--tau` | `0.3` | Conversion strength (0.1–0.5). Lower = closer to your voice, but with more artifacts |
| `--pause` | `0.8` | Seconds of silence between blocks |
| `--short-pause` | `0.35` | Seconds of silence for a standalone `...` |
| `--no-clone` | off | Skip OpenVoice and keep the edge-tts voice (no `--ref` needed) |
| `--folder` | `outputs` | Where results are saved |

Each run gets its own folder, named after `--out`, so new narrations never mix with old ones:

```
outputs/
└── module1/
    ├── module1.wav          ← full narration
    ├── script_used.txt      ← copy of the script it was made from
    └── blocks/
        ├── block_01.wav     ← each block on its own (handy for redoing just one)
        └── block_02.wav
```

Running again with the same `--out` overwrites that folder; use a new name (e.g. `module1_v2.wav`) to keep both.

### Cloned or not?

OpenVoice only copies the **timbre** of the reference voice. Rhythm, accent and fluency always come from the edge-tts voice, and the conversion adds some artifacts. So if the edge-tts voice is already close to what you want (in my case a fluent Chilean female voice, `es-CL-CatalinaNeural`), the most fluent result is to skip cloning:

```bash
python edge_to_my_voice.py --text script.txt --out module1.wav --no-clone
```

That's what I ended up using for my final narration. If you need one exact voice from a commercial service, generating directly there will sound better than converting.

> On CPU the first run takes longer (voice analysis); later runs reuse the cache in `tmp_openvoice/`. If you replace your reference clip with a different recording under the **same file name**, delete `tmp_openvoice/se_target_*.pth`.
>
> For another language, change `--voice` and rewrite `CALIBRATION_TEXT` in the script in that language.

## 9. Problems I ran into

| Problem | Fix |
|---------|-----|
| Headers like `[Slide 1] (--rate=-3% ...)` or notes were read aloud | Use the current script: `[...]` lines are never read, and their `--rate` / `--pitch` are applied |
| The result isn't fluent enough | Try `--no-clone`: conversion keeps edge-tts rhythm but adds artifacts |
| `numpy==1.22.0` / `librosa` won't install | Use Python 3.9 via `uv venv --python 3.9` |
| `av` fails to build while installing OpenVoice | `--override overrides.txt` with `faster-whisper>=1.0.0` and `av>=11` |
| `uv pip install -e` fails | Missing the dot: `uv pip install -e .` |
| Slow torch download (CUDA build) | Use the CPU index: `--index-url https://download.pytorch.org/whl/cpu` |
| The voice sounds "metallic" | Raise `--tau` (0.4–0.5) or use a cleaner reference clip |
| It doesn't sound like me | Lower `--tau`, and use an edge-tts voice of the same gender |

## 10. Responsible use

Only clone **your own voice**, or the voice of someone who has given you explicit permission. This repo does not include my reference voice clip.

## Credits

- [OpenVoice](https://github.com/myshell-ai/OpenVoice) by MyShell (MIT license)
- [edge-tts](https://github.com/rany2/edge-tts)
- Guide and script written with help from [Claude Code](https://claude.com/claude-code)
