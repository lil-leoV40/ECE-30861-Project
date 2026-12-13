"""
make_fixtures.py - Rebuilds the small media files the tester uploads.

You normally do NOT need to run this: the finished files are already saved in
pod_system_tester/fixtures/ and committed to the repo. This script exists so anyone can
see exactly how they were made (Phase 2, Section 4.2 promised repeatable test
data with recorded generation steps).

Requirements (only for re-generating): Pillow, and ffmpeg with libmp3lame/libx264.

    python -m pod_system_tester.make_fixtures          # the original fixtures
    python -m pod_system_tester.make_fixtures edges    # only the video edge cases

The two are separate so that adding the edge cases (December 12, 2026) did not
regenerate, and so change, the files every earlier run used.

DECISION: the tester ships pre-built files instead of generating them at run
time. That keeps the hosted tester free of ffmpeg, makes every run upload the
byte-for-byte same inputs, and keeps the files small so a full run is fast.

DECISION: images are 1024x1024 because Phase 2, Section 3.3 says that is the
minimum image size the pod agreed systems must accept. Audio/video are 2 seconds,
well inside the 30 second limit in AC-03.

Video edge cases (AC-03 boundary cases from the graded Phase 2 document,
used by T-33 to T-40). All H.264 / yuv420p MP4:
  edge_30s.mp4    exactly 30 s, 320x180, 10 fps, with a 440 Hz AAC track
                  (also the only fixture long enough to need the audio mark)
  edge_short.mp4  0.4 s (under 0.5 s), 320x180, 30 fps, no audio
  edge_144p.mp4   256x144, 2 s, 10 fps, no audio
  edge_4k.mp4     3840x2160, 1 s, 10 fps, no audio
  edge_60fps.mp4  60 fps, 1 s, 320x180, no audio
  corrupt.mp4     the first half of sample.mp4: starts like an MP4 but the
                  index ('moov') is missing, so it cannot be decoded

Two files per format:
  sample_*  -> uploaded to /watermark-jobs, then the result is sent to /detect
               (expected: detected = true)
  control_* -> never watermarked, sent straight to /detect
               (expected: detected = false)
"""

import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def make_image(seed):
    from PIL import Image, ImageDraw

    size = 1024
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            px[x, y] = ((x + seed * 40) % 256, (y + seed * 70) % 256,
                        ((x + y) // 2 + seed * 90) % 256)
    draw = ImageDraw.Draw(img)
    for i in range(6):  # a few shapes so it is not a pure gradient
        o = 80 + i * 140 + seed * 13
        draw.ellipse([o % 900, (o * 3) % 900, o % 900 + 120, (o * 3) % 900 + 120],
                     fill=((i * 50 + seed * 30) % 256, 200 - i * 20, 60 + i * 30))
    return img


def make_wav(path, freq):
    rate, seconds = 44100, 2
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * n / rate)))
            for n in range(rate * seconds))
        w.writeframes(frames)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def main():
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is required to regenerate fixtures.")
    FIXTURES.mkdir(exist_ok=True)

    for name, seed in (("sample", 1), ("control", 2)):
        img = make_image(seed)
        img.save(FIXTURES / f"{name}.png", format="PNG", optimize=True)
        img.save(FIXTURES / f"{name}.jpg", format="JPEG", quality=85)

        freq = 440 if name == "sample" else 660
        make_wav(FIXTURES / f"{name}.wav", freq)
        ffmpeg("-i", str(FIXTURES / f"{name}.wav"), "-codec:a", "libmp3lame",
               "-b:a", "64k", "-map_metadata", "-1", "-fflags", "+bitexact",
               str(FIXTURES / f"{name}.mp3"))
        # 2 s, 640x360, 30 fps H.264 video with an AAC audio track
        # (AC-03: video watermarking also covers the video's audio track).
        color = "teal" if name == "sample" else "orange"
        ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration=2",
               "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=2",
               "-vf", f"drawbox=x=0:y=0:w=80:h=80:color={color}:t=fill",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
               "-c:a", "aac", "-b:a", "64k", "-shortest",
               "-map_metadata", "-1", "-fflags", "+bitexact",
               str(FIXTURES / f"{name}.mp4"))

    # A tiny but real GIF, used to check that unsupported types get 415.
    from PIL import Image
    Image.new("RGB", (32, 32), (255, 0, 0)).save(FIXTURES / "unsupported.gif")

    for f in sorted(FIXTURES.iterdir()):
        print(f"{f.name:20s} {f.stat().st_size:>9,d} bytes")


EDGE_VIDEOS = {
    # name: (size, rate, seconds, with_audio)
    "edge_30s": ("320x180", 10, 30, True),
    "edge_short": ("320x180", 30, 0.4, False),
    "edge_144p": ("256x144", 10, 2, False),
    "edge_4k": ("3840x2160", 10, 1, False),
    "edge_60fps": ("320x180", 60, 1, False),
}


def make_edges():
    """The AC-03 boundary videos and one corrupt MP4 (see the module docstring)."""
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is required to regenerate fixtures.")
    for name, (size, rate, seconds, audio) in EDGE_VIDEOS.items():
        args = ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}"]
        if audio:
            args += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100"]
        args += ["-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-preset", "veryfast", "-crf", "28"]
        args += ["-c:a", "aac", "-b:a", "64k"] if audio else ["-an"]
        ffmpeg(*args, "-map_metadata", "-1", "-fflags", "+bitexact",
               str(FIXTURES / f"{name}.mp4"))
    sample = (FIXTURES / "sample.mp4").read_bytes()
    (FIXTURES / "corrupt.mp4").write_bytes(sample[:len(sample) // 2])
    for name in [*EDGE_VIDEOS, "corrupt"]:
        f = FIXTURES / f"{name}.mp4"
        print(f"{f.name:20s} {f.stat().st_size:>9,d} bytes")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["edges"]:
        make_edges()
    else:
        main()
