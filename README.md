# Roshniflow

Roshniflow runs scripts and video generation on your computer. The dashboard opens at http://127.0.0.1:3000.

## Start the studio

Use Node.js, Python and FFmpeg. On Windows, run these from the project directory:

```powershell
npm.cmd install
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r services/agents/requirements.txt
npm.cmd run dev
```

Copy `.env.example` to `.env` if you need to configure ports, FFmpeg, or a model server. Existing local model weights and video files live in `data/`.

## Make a video

1. Open **Create video**. Paste your script, or choose **Write a script locally** and enter your idea.
2. If you wrote a script locally, select **Use this script** when it finishes. You can edit the text before generating.
3. Choose your language, duration and optional voiceover or subtitles, then select **Generate video locally**.
4. **Live workflow** shows the active node. When the MP4 is ready, preview or download it there or reopen it from **Video library**.

For the built-in video model, paste one to three scenes. Each scene needs visual directions. Add a narration line if using subtitles or voiceover:

```text
Scene 1
Visuals: A hiker unfolds a map on a forest trail.
Narration: Every step is a journey.
```

## Models

Open **Local models** to check readiness or run the built-in setup. Built-in video generates a 15-second CPU draft. It can take several minutes per scene. The built-in Windows voice is English. You can also connect a compatible loopback model server. Its `/generate` request receives the pasted text in both `script` and `brief`.

## Checks

```powershell
npm.cmd run typecheck
npm.cmd test
```
