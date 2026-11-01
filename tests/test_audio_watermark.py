"""WAV codec and Flask API regression tests; no hosted calls."""
from io import BytesIO
import time
import wave

import numpy as np
import pytest

from img_upload_web import audio_watermark as audio, job_store


def wav_bytes(channels=1, rate=44100, count=88213, silent=False, width=2):
    t = np.arange(count)/rate
    signal = np.zeros(count) if silent else 0.12*np.sin(2*np.pi*440*t)
    if channels > 1:
        signal = np.column_stack([signal] * channels)
    output = BytesIO()
    with wave.open(output, 'wb') as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(np.rint(signal*32768).astype('<i2').tobytes()
                           if width == 2 else b'\0'*(count*channels*width))
    return output.getvalue()


@pytest.mark.parametrize('channels,rate,silent', [(1,16000,False), (2,48000,False), (1,44100,True)])
def test_saved_wav_verified_and_repeat_preserves_samples(tmp_path, channels, rate, silent):
    source, marked, repeated = [tmp_path/name for name in ('source.wav','marked.wav','repeated.wav')]
    source.write_bytes(wav_bytes(channels=channels, rate=rate, silent=silent))
    assert not audio.detect_audio(source)['detected']
    assert audio.embed_audio(source, marked)['detected']
    assert audio.detect_audio(marked)['confidence'] == 1
    audio.embed_audio(marked, repeated)
    with audio.open_wav(source) as original, audio.open_wav(marked) as saved, audio.open_wav(repeated) as again:
        assert original.getparams() == saved.getparams() == again.getparams()
        assert saved.readframes(saved.getnframes()) == again.readframes(again.getnframes())


def test_missing_block_is_not_full_coverage(tmp_path):
    source, marked = tmp_path/'source.wav', tmp_path/'marked.wav'
    source.write_bytes(wav_bytes())
    audio.embed_audio(source, marked)
    with audio.open_wav(marked) as reader:
        params = reader.getparams()
        samples = bytearray(reader.readframes(reader.getnframes()))
    first = next(audio.block_lengths(params.nframes)) * params.nchannels * 2
    samples[:first] = b'\0'*first
    with wave.open(str(marked), 'wb') as writer:
        writer.setparams(params)
        writer.writeframes(samples)
    result = audio.detect_audio(marked)
    assert not result['detected']
    assert 0 < result['confidence'] < 1


def test_failed_verification_deletes_output(tmp_path, monkeypatch):
    source, marked = tmp_path/'source.wav', tmp_path/'marked.wav'
    source.write_bytes(wav_bytes())
    monkeypatch.setattr(audio, 'detect_audio', lambda _: {'detected': False})
    with pytest.raises(ValueError, match='verification'):
        audio.embed_audio(source, marked)
    assert not marked.exists()


@pytest.mark.parametrize('options', [{'width':3}, {'count':10}, {'channels':3}, {'rate':8000}])
def test_unsupported_wav_parameters(options):
    with pytest.raises(ValueError):
        audio.validate_wav(BytesIO(wav_bytes(**options)))


def test_truncated_wav_rejected():
    stream = BytesIO(wav_bytes()[:-100])
    with pytest.raises(ValueError, match='truncated'):
        audio.validate_wav(stream)
    assert stream.tell() == 0


@pytest.fixture
def audio_api(tmp_path, monkeypatch):
    monkeypatch.setattr(job_store, 'DB_PATH', tmp_path/'jobs.db')
    from img_upload_web import main
    job_store.init_db()
    for attribute in ('UPLOAD_FOLDER', 'OUTPUT_FOLDER'):
        folder = tmp_path/attribute.lower()
        folder.mkdir()
        monkeypatch.setattr(main, attribute, folder)
    yield main.app.test_client(), main


def wait_for_job(client, job_id):
    deadline = time.monotonic()+10
    while time.monotonic() < deadline:
        response = client.get('/watermark-jobs/'+job_id)
        assert response.status_code == 200
        job = response.get_json()
        if job['status'] in ('completed', 'failed'):
            return job
        time.sleep(0.02)
    pytest.fail('Job did not finish within test deadline.')


def test_audio_api_roundtrip_without_image_survey(audio_api):
    client, main = audio_api
    control = client.post('/detect', data={'file':(BytesIO(wav_bytes()), 'source.wav')})
    assert control.status_code == 200
    assert control.get_json()['detected'] is False
    response = client.post('/watermark-jobs', data={'file':(BytesIO(wav_bytes()), 'SOURCE.WAV')})
    assert response.status_code == 202
    job = response.get_json()
    assert job['mediaKind'] == 'audio'
    assert wait_for_job(client, job['id'])['status'] == 'completed'
    output = client.get('/watermark-jobs/'+job['id']+'/result')
    assert output.status_code == 200
    assert output.data.startswith(b'RIFF')
    result = client.post('/detect', data={'file':(BytesIO(output.data), 'result.wav')})
    assert result.status_code == 200
    assert result.get_json()['detected'] is True
    assert result.get_json()['mediaKind'] == 'audio'
    assert not list(main.UPLOAD_FOLDER.iterdir())


def test_failed_job_blocks_direct_download(audio_api, monkeypatch):
    client, main = audio_api
    def fail(*args):
        raise ValueError('Forced verification failure')
    monkeypatch.setattr(main, 'embed_audio', fail)
    response = client.post('/watermark-jobs', data={'file':(BytesIO(wav_bytes()), 'source.wav')})
    job_id = response.get_json()['id']
    assert wait_for_job(client, job_id)['status'] == 'failed'
    assert client.get('/watermark-jobs/'+job_id+'/result').status_code == 409
    assert not list(main.OUTPUT_FOLDER.iterdir())


@pytest.mark.parametrize('endpoint', ['/watermark-jobs','/detect'])
@pytest.mark.parametrize('filename,contents,status', [
    ('bad.wav', b'not a WAV', 400),
    ('bad.wav', wav_bytes()[:-100], 400),
    ('unsupported.mp3', b'audio', 415),
], ids=['invalid-wav', 'truncated-wav', 'unsupported-mp3'])
def test_audio_api_validation(audio_api, endpoint, filename, contents, status):
    client, _ = audio_api
    response = client.post(endpoint, data={'file':(BytesIO(contents),filename)})
    assert response.status_code == status
    assert response.get_json()['message']
