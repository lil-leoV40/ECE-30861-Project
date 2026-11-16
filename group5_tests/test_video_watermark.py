"""Real MP4 processing checks; generated clips require no private media."""
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import time

import pytest

from watermark_service import video_watermark as video

needs_ffmpeg = pytest.mark.skipif(not all(shutil.which(t) for t in ('ffmpeg', 'ffprobe')), reason='Requires FFmpeg')
needs_audio = pytest.mark.skipif(not shutil.which('audiowmark'), reason='Requires audiowmark; use Docker')


def make_clip(path, sound=False, silent=False, seconds=2):
    args = ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=10']
    if sound:
        args += ['-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=mono' if silent else 'sine=frequency=440:sample_rate=44100']
    args += ['-t', str(seconds), '-c:v', 'libx264', '-pix_fmt', 'yuv420p']
    if sound:
        args += ['-c:a', 'aac', '-b:a', '192k']
    subprocess.run(args + ['-n', str(path)], check=True, capture_output=True)
    return path


@needs_ffmpeg
@pytest.mark.parametrize('status,codes', [('generated', [1]), ('edited', [1, 5]), ('both', [3, 5]), ('both', [1, 3, 5, 6])])
def test_picture_only_roundtrip_and_unmarked_control(tmp_path, status, codes):
    source = make_clip(tmp_path / 'source.mp4')
    output = tmp_path / 'output.mp4'
    assert not video.detect_video(source)['detected']
    result = video.embed_video(source, output, status, codes)
    assert result['detected'] and result['visualDetected']
    assert result['audioDetected'] is None and not result['audioPresent']
    assert result['decoded'] == {'ai_status': video.PayloadCodec.AI_STATUSES[status], 'ai_count': len(codes), 'ai_codes': codes}
    before, after = video.inspect_video(source), video.inspect_video(output)
    assert before == after


@needs_ffmpeg
@needs_audio
def test_video_sound_roundtrip_and_missing_component(tmp_path):
    source = make_clip(tmp_path / 'source.mp4', sound=True, seconds=12)
    output = tmp_path / 'output.mp4'
    result = video.embed_video(source, output, 'generated', [1])
    assert result['detected'] and result['visualDetected'] and result['audioDetected']
    unmarked_sound = tmp_path / 'mixed.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(output), '-i', str(source),
                    '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', str(unmarked_sound)], check=True)
    result = video.detect_video(unmarked_sound)
    assert result['visualDetected'] and not result['audioDetected'] and not result['detected']
    picture_removed = tmp_path / 'picture-removed.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(source), '-i', str(output),
                    '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', str(picture_removed)], check=True)
    result = video.detect_video(picture_removed)
    assert not result['visualDetected'] and result['audioDetected'] and not result['detected']


@needs_ffmpeg
@needs_audio
def test_silent_audio_track_cannot_claim_success(tmp_path):
    source = make_clip(tmp_path / 'silent.mp4', sound=True, silent=True, seconds=2)
    output = tmp_path / 'output.mp4'
    with pytest.raises((video.VideoProcessingError, ValueError)):
        video.embed_video(source, output, 'generated', [1])
    assert not output.exists()


@needs_ffmpeg
def test_video_api_upload_poll_download_detect_and_failure(tmp_path, monkeypatch):
    from watermark_service import main, job_store
    monkeypatch.setattr(job_store, 'DB_PATH', tmp_path / 'jobs.db')
    job_store.init_db()
    for name in ('UPLOAD_FOLDER', 'OUTPUT_FOLDER'):
        path = tmp_path / name
        path.mkdir()
        monkeypatch.setattr(main, name, path)
    client = main.app.test_client()
    source = make_clip(tmp_path / 'source.mp4')
    def upload():
        return client.post('/watermark-jobs', data={'file': (BytesIO(source.read_bytes()), 'clip.mp4'),
                           'ai_status': 'generated', 'ai_tools': 'openai'})
    response = upload()
    assert response.status_code == 202 and response.json['mediaKind'] == 'video'
    job_id = response.json['id']
    def wait(job_id):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            job = client.get('/watermark-jobs/' + job_id).json
            if job['status'] in ('completed', 'failed'):
                return job
            time.sleep(.05)
        pytest.fail('Video job did not finish')
    assert wait(job_id)['status'] == 'completed'
    response = client.get('/watermark-jobs/' + job_id + '/result')
    data = response.data
    response.close()
    assert response.status_code == 200 and response.mimetype == 'video/mp4'
    result = client.post('/detect', data={'file': (BytesIO(data), 'result.mp4')})
    assert result.status_code == 200 and result.json['visualDetected']
    assert not list(main.UPLOAD_FOLDER.glob('*'))
    def fail(*args):
        raise video.VideoProcessingError('Final MP4 watermark verification failed.')
    monkeypatch.setattr(main, 'embed_video', fail)
    response = upload()
    failed_id = response.json['id']
    assert wait(failed_id)['status'] == 'failed'
    assert client.get('/watermark-jobs/' + failed_id + '/result').status_code == 409
    assert not list(main.OUTPUT_FOLDER.glob(failed_id + '*'))


@needs_ffmpeg
def test_reject_unsupported_limits_and_invalid_upload(tmp_path, monkeypatch):
    source = make_clip(tmp_path / 'source.mp4')
    monkeypatch.setattr(video, 'MAX_SECONDS', 1)
    with pytest.raises(ValueError, match='30 seconds'):
        video.inspect_video(source)
    from watermark_service import main
    response = main.app.test_client().post('/detect', data={'file': (BytesIO(b'not MP4'), 'bad.mp4')})
    assert response.status_code == 400


@needs_ffmpeg
def test_verification_failure_removes_output(tmp_path, monkeypatch):
    source = make_clip(tmp_path / 'source.mp4')
    output = tmp_path / 'output.mp4'
    monkeypatch.setattr(video, 'detect_video', lambda *a: {'detected': False})
    with pytest.raises(video.VideoProcessingError, match='verification'):
        video.embed_video(source, output, 'generated', [1])
    assert not output.exists()


def test_deadline_is_enforced_before_tool_run():
    with pytest.raises(video.VideoProcessingError, match='300 second'):
        video.run(['ffprobe'], time.monotonic() - 1)


def test_blocked_child_process_is_killed_at_deadline():
    import sys
    with pytest.raises(video.VideoProcessingError, match='time limit'):
        with video.pipe_process([sys.executable, '-c', 'import time; time.sleep(20)'],
                                time.monotonic() + .1, stdout=subprocess.PIPE) as child:
            assert child.stdout.read() == b''
    assert child.poll() is not None
