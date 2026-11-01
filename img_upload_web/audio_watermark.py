"""Aligned PCM-WAV watermark. See README.md for validation and limitations.

The public pattern and threshold were evaluated on a small synthetic dataset.
Detection is not proof of AI origin and confidence is not a probability.
"""
from pathlib import Path
import wave

import numpy as np

BLOCK_SIZE = 4096
STRENGTH = 0.04
# Midpoint separating 30 marked and 30 unmarked synthetic calibration files.
# Evaluated separately on 100 normal and 200 quiet synthetic negative controls.
DETECTION_THRESHOLD = 0.035197216340624234
WATERMARK_FLOOR_LSB = 1


def open_wav(source):
    """Open a supported path/stream. The caller owns an uploaded stream."""
    if isinstance(source, (str, Path)):
        source = str(source)
    reader = wave.open(source, "rb")
    if (
        reader.getcomptype() != "NONE"
        or reader.getsampwidth() != 2
        or reader.getnchannels() not in (1, 2)
        or not 16_000 <= reader.getframerate() <= 48_000
        or reader.getnframes() < BLOCK_SIZE
    ):
        reader.close()
        raise ValueError(
            "Use a 16-bit PCM WAV, mono or stereo, at 16–48 kHz, "
            "with at least 4096 sample frames."
        )
    return reader


def block_lengths(total):
    # Spread the remainder across blocks: no unmarked short ending.
    count = max(1, total // BLOCK_SIZE)
    size, extra = divmod(total, count)
    for index in range(count):
        yield size + (index < extra)


def marker(length, sample_rate):
    rng = np.random.default_rng(30861 + length + sample_rate)
    frequencies = np.fft.rfftfreq(length, 1 / sample_rate)
    selected = (frequencies >= 1000) & (frequencies <= 5000)
    spectrum = np.zeros(len(frequencies), dtype=np.complex128)
    spectrum[selected] = np.exp(1j * rng.uniform(0, 2*np.pi, selected.sum()))
    pattern = np.fft.irfft(spectrum, n=length)
    return pattern / np.sqrt(np.mean(pattern**2))


def read_block(reader, count):
    raw = reader.readframes(count)
    if len(raw) != count * reader.getnchannels() * 2:
        raise ValueError("The WAV file is truncated.")
    return (
        np.frombuffer(raw, dtype="<i2")
        .reshape(count, reader.getnchannels()).astype(np.float64) / 32768
    )


def validate_wav(stream):
    """Validate both the WAV header and declared data before creating a job."""
    try:
        with open_wav(stream) as reader:
            for count in block_lengths(reader.getnframes()):
                read_block(reader, count)
    finally:
        stream.seek(0)


def detect_audio(path):
    passed = checked = 0
    with open_wav(path) as reader:
        for count in block_lengths(reader.getnframes()):
            signal = read_block(reader, count)
            pattern = marker(count, reader.getframerate())
            for channel in range(reader.getnchannels()):
                samples = signal[:, channel]
                rms = np.sqrt(np.mean(samples**2))
                score = float(np.mean(samples*pattern) / rms) if rms else 0.0
                passed += score >= DETECTION_THRESHOLD
                checked += 1
    detected = bool(passed == checked)
    return {
        "detected": detected,
        "confidence": float(passed / checked),
        "mediaKind": "audio",
        "message": (
            "An audio watermark was detected throughout the recording."
            if detected else
            "An audio watermark was not detected throughout the recording."
        ),
        "checkedBlockChannels": checked,
    }


def embed_audio(input_path, output_path):
    """Only return after every block/channel in the saved output verifies."""
    output_path = Path(output_path)
    if Path(input_path).resolve() == output_path.resolve():
        raise ValueError("Input and output must be separate files.")
    if output_path.exists():
        raise ValueError("Refusing to overwrite an existing output.")
    try:
        already_marked = detect_audio(input_path)["detected"]
        with open_wav(input_path) as reader, wave.open(str(output_path), "wb") as writer:
            writer.setparams(reader.getparams())
            for count in block_lengths(reader.getnframes()):
                signal = read_block(reader, count)
                if not already_marked:
                    pattern = marker(count, reader.getframerate())
                    for channel in range(reader.getnchannels()):
                        samples = signal[:, channel]
                        rms = np.sqrt(np.mean(samples**2))
                        amplitude = max(STRENGTH*rms, WATERMARK_FLOOR_LSB/32768)
                        projection = np.mean(samples*pattern)
                        signal[:, channel] = samples - projection*pattern + amplitude*pattern
                if np.max(np.abs(signal)) > 32767/32768:
                    raise ValueError("Watermarking would clip the audio.")
                writer.writeframes(np.rint(signal*32768).astype("<i2").tobytes())
        result = detect_audio(output_path)
        if not result["detected"]:
            raise ValueError("Saved audio output failed watermark verification.")
        return result
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
