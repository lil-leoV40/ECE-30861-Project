"""Audio failure paths and real audiowmark/FFmpeg integration tests."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import time
import wave

import numpy as np
import pytest
from werkzeug.datastructures import FileStorage
from watermark_service import audio_watermark as audio, job_store

needs_audio = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("audiowmark", "ffmpeg", "ffprobe")),
    reason="Requires audiowmark, ffmpeg and ffprobe; use the application Docker environment",
)


def wav_bytes(channels=1, seconds=12, silent=False):
    t = np.arange(int(44100 * seconds)) / 44100
    signal = np.zeros(len(t)) if silent else 0.12 * np.sin(2 * np.pi * 440 * t)
    if channels > 1:
        signal = np.column_stack([signal] * channels)
    output = BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(44100)
        writer.writeframes(np.rint(signal * 32768).astype("<i2").tobytes())
    return output.getvalue()


@pytest.fixture
def audio_api(tmp_path, monkeypatch):
    monkeypatch.setattr(job_store, "DB_PATH", tmp_path / "jobs.db")
    from watermark_service import main
    job_store.init_db()
    for attribute in ("UPLOAD_FOLDER", "OUTPUT_FOLDER"):
        folder = tmp_path / attribute.lower()
        folder.mkdir()
        monkeypatch.setattr(main, attribute, folder)
    yield main.app.test_client(), main


def wait_for_job(client, job_id):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        response = client.get("/watermark-jobs/" + job_id)
        assert response.status_code == 200
        job = response.get_json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.02)
    pytest.fail("Job did not finish within test deadline.")


@pytest.mark.parametrize("extension", ["wav", "mp3"])
@needs_audio
def test_audio_api_roundtrip_without_image_survey(audio_api, tmp_path, extension):
    client, main = audio_api
    source = tmp_path / "source.wav"
    source.write_bytes(wav_bytes())
    if extension == "mp3":
        encoded = tmp_path / "source.mp3"
        audio.run_command(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-b:a", "128k", str(encoded)])
        source = encoded
    original = source.read_bytes()
    control = client.post("/detect", data={"file": (BytesIO(original), source.name)})
    assert control.status_code == 200
    assert control.get_json()["detected"] is False
    response = client.post("/watermark-jobs", data={"file": (BytesIO(original), source.name.upper())})
    assert response.status_code == 202
    job = response.get_json()
    assert job["mediaKind"] == "audio"
    assert wait_for_job(client, job["id"])["status"] == "completed"
    output = client.get("/watermark-jobs/" + job["id"] + "/result")
    assert output.status_code == 200
    assert output.data != original
    assert output.data.startswith(b"RIFF") if extension == "wav" else output.mimetype == "audio/mpeg"
    result = client.post("/detect", data={"file": (BytesIO(output.data), "result." + extension)})
    assert result.status_code == 200
    assert result.get_json()["detected"] is True
    assert "checkedBlockChannels" not in result.get_json()
    marked, repeated = tmp_path / ("marked." + extension), tmp_path / ("repeated." + extension)
    marked.write_bytes(output.data)
    assert audio.embed_audio(marked, repeated)["detected"]
    assert repeated.read_bytes() == output.data
    assert not list(main.UPLOAD_FOLDER.iterdir())


@needs_audio
def test_stereo_duration_and_channel_count_preserved(tmp_path):
    source, marked = tmp_path / "source.wav", tmp_path / "marked.wav"
    source.write_bytes(wav_bytes(channels=2))
    assert audio.embed_audio(source, marked)["detected"]
    with wave.open(str(marked)) as reader:
        assert reader.getnchannels() == 2
        assert reader.getframerate() == 44100
        assert reader.getnframes() == 12 * 44100


@needs_audio
def test_silence_fails_verification_and_deletes_output(tmp_path):
    source, marked = tmp_path / "silence.wav", tmp_path / "marked.wav"
    source.write_bytes(wav_bytes(silent=True))
    with pytest.raises(ValueError, match="verification"):
        audio.embed_audio(source, marked)
    assert not marked.exists()


@needs_audio
def test_failed_verification_checks_and_deletes_final_mp3(tmp_path, monkeypatch):
    source, marked = tmp_path / "source.mp3", tmp_path / "marked.mp3"
    wav = tmp_path / "source.wav"
    wav.write_bytes(wav_bytes())
    audio.run_command(["ffmpeg", "-nostdin", "-v", "error", "-i", str(wav), str(source)])
    checked = []
    def reject_final(path):
        checked.append(Path(path))
        assert Path(path).is_file()
        return {"detected": False}
    monkeypatch.setattr(audio, "detect_audio", reject_final)
    with pytest.raises(ValueError, match="verification"):
        audio.embed_audio(source, marked)
    assert checked == [marked]
    assert not marked.exists()


@needs_audio
def test_failed_job_blocks_direct_download(audio_api, monkeypatch):
    client, main = audio_api
    def fail(*args):
        raise ValueError("Forced verification failure")
    monkeypatch.setattr(main, "embed_audio", fail)
    response = client.post("/watermark-jobs", data={"file": (BytesIO(wav_bytes()), "source.wav")})
    assert response.status_code == 202
    job_id = response.get_json()["id"]
    assert wait_for_job(client, job_id)["status"] == "failed"
    assert client.get("/watermark-jobs/" + job_id + "/result").status_code == 409
    assert not list(main.OUTPUT_FOLDER.iterdir())


@pytest.mark.parametrize("endpoint", ["/watermark-jobs", "/detect"])
@pytest.mark.parametrize("case", ["invalid-wav", "truncated-wav", "invalid-mp3", "mismatched-extension", "three-channels"])
@needs_audio
def test_audio_api_validation(audio_api, endpoint, case):
    client, _ = audio_api
    filename = "bad.mp3" if case in ("invalid-mp3", "mismatched-extension") else "bad.wav"
    contents = {
        "invalid-wav": b"not WAV", "invalid-mp3": b"not MP3",
        "truncated-wav": wav_bytes(seconds=1)[:-100],
        "mismatched-extension": wav_bytes(seconds=1),
        "three-channels": wav_bytes(channels=3, seconds=1),
    }[case]
    response = client.post(endpoint, data={"file": (BytesIO(contents), filename)})
    assert response.status_code == 400
    assert response.get_json()["message"]


@pytest.mark.parametrize("failure", ["missing", "timeout", "exit"])
def test_tool_failures_are_server_errors(monkeypatch, failure):
    def broken(*args, **kwargs):
        if failure == "missing":
            raise FileNotFoundError("ffmpeg")
        if failure == "timeout":
            raise subprocess.TimeoutExpired("ffmpeg", 120)
        return subprocess.CompletedProcess(args[0], 1)
    monkeypatch.setattr(audio.subprocess, "run", broken)
    with pytest.raises(audio.AudioProcessingError):
        audio.run_command(["ffmpeg", "-version"])


@pytest.mark.parametrize("endpoint", ["/watermark-jobs", "/detect"])
def test_missing_audio_tools_return_500(audio_api, monkeypatch, endpoint):
    client, main = audio_api
    def unavailable(*args):
        raise audio.AudioProcessingError("Required audio processing software is unavailable.")
    monkeypatch.setattr(main, "validate_audio_upload", unavailable)
    response = client.post(endpoint, data={"file": (BytesIO(b"audio"), "file.mp3")})
    assert response.status_code == 500
    assert response.get_json()["code"] == "processing_failed"


@pytest.mark.parametrize("bits,expected", [(audio.WATERMARK_MESSAGE, True), ("f" * 32, False), (None, False)])
def test_detector_requires_exact_application_message(tmp_path, monkeypatch, bits, expected):
    report = tmp_path / "report.json"
    def detector(*args, **kwargs):
        report.write_text(json.dumps({"matches": [{"bits": bits}]}))
    monkeypatch.setattr(audio, "run_command", detector)
    assert audio.find_message(tmp_path / "input.wav", report) is expected


def test_malformed_detector_report_is_server_error(tmp_path, monkeypatch):
    report = tmp_path / "report.json"
    report.write_text('{"matches": "invalid"}')
    monkeypatch.setattr(audio, "run_command", lambda *args: None)
    with pytest.raises(audio.AudioProcessingError):
        audio.find_message(tmp_path / "input.wav", report)


@needs_audio
def test_decoded_size_limit_is_enforced(tmp_path, monkeypatch):
    source = tmp_path / "source.wav"
    source.write_bytes(wav_bytes(seconds=1))
    monkeypatch.setattr(audio, "MAX_DECODED_BYTES", 1000)
    with pytest.raises(ValueError, match="too large"):
        audio.decode_audio(source, tmp_path / "decoded.wav")


@needs_audio
def test_upload_rewound_and_temporary_files_cleaned(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.tempfile, "tempdir", str(tmp_path))
    upload = FileStorage(stream=BytesIO(b"invalid WAV"), filename="bad.wav")
    with pytest.raises(ValueError):
        audio.validate_audio_upload(upload)
    assert upload.stream.tell() == 0
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("existing", [False, True])
def test_embed_preserves_source_and_existing_output(tmp_path, existing):
    source = tmp_path / "source.wav"
    source.write_bytes(b"keep this")
    target = tmp_path / "target.wav" if existing else source
    if existing:
        target.write_bytes(b"keep this too")
    with pytest.raises(ValueError):
        audio.embed_audio(source, target)
    assert source.read_bytes() == b"keep this"
    if existing:
        assert target.read_bytes() == b"keep this too"
