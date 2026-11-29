"""Shared local FFmpeg utilities."""
import os
import re
import shutil
import subprocess

def ffmpeg():
    configured = os.environ.get('FFMPEG_PATH') or shutil.which('ffmpeg')
    if configured: return configured
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError: return None


def media_duration(path):
    process = subprocess.run([ffmpeg(), '-hide_banner', '-i', str(path)], capture_output=True, timeout=30)
    match = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', process.stderr.decode(errors='replace'))
    if not match: raise RuntimeError('Cannot read media duration')
    h, m, s = map(float, match.groups())
    return h * 3600 + m * 60 + s


def run_ffmpeg(args, cwd):
    p = subprocess.run([ffmpeg(), '-hide_banner', '-loglevel', 'error', '-y', *args], cwd=cwd, capture_output=True, timeout=900)
    if p.returncode: raise RuntimeError('FFmpeg failed: ' + p.stderr.decode(errors='replace')[-1200:])


def timestamp(seconds):
    ms = round(seconds * 1000)
    return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'
