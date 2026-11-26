"""Recover a completed-asset job using local FFmpeg only; never invokes generation."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'services' / 'agents'))
from server import Studio
from production import render


def main(video_id):
    if not re.fullmatch('[a-f0-9]{32}', video_id): raise ValueError('Invalid production ID')
    store = Studio(ROOT / 'data' / 'studio.sqlite3')
    directory = ROOT / 'data' / 'media' / video_id
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT payload FROM videos WHERE id=?', (video_id,)).fetchone()
        if not row: raise ValueError('Production not found')
        video = json.loads(row[0])
        if video['status'] not in ['failed', 'interrupted']: raise ValueError('Only a failed/interrupted production can be recovered')
        if not video.get('scenes'): raise ValueError('No generated scenes to recover')
        options = video.get('options', {})
        if options.get('output') == 'images': raise ValueError('This production is an image set, not an MP4 job')
        for scene in video['scenes']:
            sid = scene['id']
            if options.get('voice', True) and not (directory / f'voice-{sid}.mp3').is_file(): raise ValueError('Missing narration; offline recovery stopped')
            if not any((directory / f'scene-{sid}.{ext}').is_file() for ext in ['jpg', 'png', 'mp4']): raise ValueError('Missing visual asset; offline recovery stopped')
        video['status'], video['error'] = 'rendering', None
        store.save(db, video, 'local_render_recovery_started')
    try:
        output = render(directory, video['scenes'], video['duration'], voice=options.get('voice', True), subtitles=options.get('subtitles', True), prefer_video=options.get('visual_mode')=='generated_video',quality=options.get('quality','standard'))
        video['render'] = {**output, 'mp4': f'/api/media/{video_id}/final.mp4', 'captions': f'/api/media/{video_id}/captions.srt' if options.get('subtitles', True) else None}
        video['status'], video['error'] = 'review', None
        with store.db() as db: store.save(db, video, 'local_render_recovery_complete')
        print(json.dumps({'status':'review','file':str(directory/'final.mp4'),'duration':output['duration'],'bytes':output['bytes'],'api_calls':0}))
    except Exception as error:
        video['status'], video['error'] = 'failed', str(error)
        with store.db() as db: store.save(db, video, 'local_render_recovery_failed')
        raise


if __name__ == '__main__': main(sys.argv[1])
