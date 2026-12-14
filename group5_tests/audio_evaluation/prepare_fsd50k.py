"""Download a deterministic real-audio pilot from the official FSD50K release.

HTTP byte ranges retrieve individual members of the split ZIP. No full audio
archive is downloaded. Metadata MD5s and member CRCs are checked; the resulting
manifest records SHA256s, attribution, selection rules and measured durations.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import struct
import wave
import zipfile
import zlib

import requests

BASE = 'https://zenodo.org/records/4060432/files/'
METADATA = {
    'FSD50K.ground_truth.zip': 'ca27382c195e37d2269c4c866dd73485',
    'FSD50K.metadata.zip': 'b9ea0c829a411c1d42adb9da539ed237',
}
TARGETS = [
    ('speech', 'Male_speech_and_man_speaking'),
    ('speech', 'Female_speech_and_woman_speaking'),
    ('speech', 'Speech'),
    ('music', 'Piano'), ('music', 'Acoustic_guitar'), ('music', 'Music'),
    ('environment', 'Rain'), ('environment', 'Wind'),
    ('environment', 'Traffic_noise_and_roadway_noise'),
]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Release:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers['User-Agent'] = 'ECE30861-audio-evaluation/1.0'
        self.sizes = {}

    def range(self, name, start, end):
        # Fail rather than silently download gigabytes if ranges stop working.
        with self.session.get(BASE + name, params={'download': '1'},
                              headers={'Range': f'bytes={start}-{end}'},
                              stream=True, timeout=90) as response:
            if response.status_code != 206:
                raise RuntimeError(f'{name}: server did not honor byte range')
            bounds, total = response.headers['Content-Range'].split(' ')[1].split('/')
            if bounds != f'{start}-{end}':
                raise RuntimeError(f'{name}: unexpected Content-Range {bounds}')
            self.sizes[name] = int(total)
            data = response.raw.read(end - start + 2)
        if len(data) != end - start + 1:
            raise RuntimeError(f'{name}: incorrect range length')
        return data

    def size(self, name):
        if name not in self.sizes:
            self.range(name, 0, 0)
        return self.sizes[name]

    def metadata(self, name):
        with self.session.get(BASE + name, params={'download': '1'}, timeout=90) as response:
            response.raise_for_status()
            data = response.content
        if hashlib.md5(data).hexdigest() != METADATA[name]:
            raise RuntimeError(f'Metadata checksum mismatch: {name}')
        return data

    def index(self):
        name = 'FSD50K.eval_audio.zip'
        size = self.size(name)
        tail = self.range(name, size - 65557, size - 1)
        position = tail.rfind(b'PK\x05\x06')
        if position < 0:
            raise RuntimeError('ZIP directory footer not found')
        _, disk, directory_disk, _, count, length, offset, _ = struct.unpack_from(
            '<4s4H2IH', tail, position)
        if disk != 1 or directory_disk != 1:
            raise RuntimeError('Unexpected split ZIP layout')
        raw = self.range(name, offset, offset + length - 1)
        return parse_directory(raw, count)

    def member(self, entry):
        names = ['FSD50K.eval_audio.z01', 'FSD50K.eval_audio.zip']

        def read(disk, offset, length):
            data = bytearray()
            while length:
                name = names[disk]
                take = min(length, self.size(name) - offset)
                if take <= 0:
                    raise RuntimeError('Invalid ZIP member offset')
                data.extend(self.range(name, offset, offset + take - 1))
                length -= take
                offset = 0
                disk += 1
            return bytes(data)

        disk, offset = entry['disk'], entry['offset']
        header = read(disk, offset, 30)
        fields = struct.unpack('<4s5H3I2H', header)
        if fields[0] != b'PK\x03\x04' or fields[2] & 1:
            raise RuntimeError('Unsupported ZIP member header')
        skip = 30 + fields[9] + fields[10]
        offset += skip
        while offset >= self.size(names[disk]):
            offset -= self.size(names[disk])
            disk += 1
        compressed = read(disk, offset, entry['compressed'])
        if entry['method'] == 8:
            data = zlib.decompress(compressed, -15)
        elif entry['method'] == 0:
            data = compressed
        else:
            raise RuntimeError('Unsupported ZIP compression')
        if len(data) != entry['size'] or zlib.crc32(data) != entry['crc']:
            raise RuntimeError('Audio member integrity check failed')
        return data


def parse_directory(raw, count):
    entries, position = {}, 0
    for _ in range(count):
        fields = struct.unpack_from('<4s6H3I5H2I', raw, position)
        if fields[0] != b'PK\x01\x02':
            raise ValueError('Invalid ZIP central directory')
        name_length, extra_length, comment_length = fields[10:13]
        name = raw[position + 46:position + 46 + name_length].decode('utf-8')
        entries[name] = dict(method=fields[4], crc=fields[7], compressed=fields[8],
                             size=fields[9], disk=fields[13], offset=fields[16])
        position += 46 + name_length + extra_length + comment_length
    return entries


def allowed_license(url):
    return ('creativecommons.org/publicdomain/zero/' in url or
            'creativecommons.org/licenses/by/' in url)


def prepare(output, minimum_seconds):
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / 'manifest.json'
    if manifest_path.exists():
        raise ValueError('Manifest already exists; use a new output directory')
    release = Release()
    archives = {name: release.metadata(name) for name in METADATA}
    with zipfile.ZipFile(io.BytesIO(archives['FSD50K.ground_truth.zip'])) as archive:
        rows = list(csv.DictReader(io.StringIO(
            archive.read('FSD50K.ground_truth/eval.csv').decode())))
    with zipfile.ZipFile(io.BytesIO(archives['FSD50K.metadata.zip'])) as archive:
        info = json.loads(archive.read('FSD50K.metadata/eval_clips_info_FSD50K.json'))
    index = release.index()
    samples, used_ids, used_uploaders = [], set(), set()
    for category, target in TARGETS:
        found = False
        for row in sorted(rows, key=lambda item: int(item['fname'])):
            clip_id = row['fname']
            labels = row['labels'].split(',')
            metadata = info[clip_id]
            if (target not in labels or clip_id in used_ids or
                    metadata['uploader'] in used_uploaders or
                    not allowed_license(metadata['license']) or
                    'Speech_synthesizer' in labels):
                continue
            entry = index[f'FSD50K.eval_audio/{clip_id}.wav']
            # Cheap preliminary filter; real duration is checked after download.
            if entry['size'] < minimum_seconds * 44100 * 2:
                continue
            data = release.member(entry)
            with wave.open(io.BytesIO(data)) as audio:
                duration = audio.getnframes() / audio.getframerate()
                channels, rate = audio.getnchannels(), audio.getframerate()
            if duration < minimum_seconds:
                continue
            destination = output / f'{clip_id}.wav'
            if destination.exists() and sha256(destination.read_bytes()) != sha256(data):
                raise ValueError(f'Refusing to overwrite different audio: {destination}')
            destination.write_bytes(data)
            sample = dict(id=clip_id, category=category, selection_label=target,
                          labels=labels, file=destination.name, sha256=sha256(data),
                          duration_seconds=duration, channels=channels, sample_rate=rate,
                          source_url=f'https://freesound.org/s/{clip_id}/', **metadata)
            samples.append(sample)
            used_ids.add(clip_id)
            used_uploaders.add(metadata['uploader'])
            print(f'{category}: {clip_id} ({duration:.3f}s) {metadata["title"]}', flush=True)
            found = True
            break
        if not found:
            raise ValueError(f'No eligible recording for {target}')
    manifest = dict(dataset='FSD50K v1.0 evaluation split',
                    dataset_url='https://zenodo.org/records/4060432',
                    dataset_license='CC-BY; individual clip licenses recorded below',
                    selection='Ascending numeric ID per target, CC0/CC-BY only, distinct uploaders; '
                              'exclude Speech_synthesizer; no filtering by watermark outcomes',
                    minimum_seconds=minimum_seconds, targets=TARGETS,
                    metadata_sha256={name: sha256(data) for name, data in archives.items()},
                    samples=samples)
    # Pin default selection to the reviewed source manifest, independent of
    # subsequent evaluation outcomes. Never replace failures with other clips.
    lock_path = Path(__file__).with_name('fsd50k-pilot.json')
    if minimum_seconds == 10 and lock_path.exists():
        locked = json.loads(lock_path.read_text(encoding='utf-8'))
        if ([(sample['id'], sample['sha256']) for sample in samples] !=
                [(sample['id'], sample['sha256']) for sample in locked['samples']]):
            raise ValueError('Default selection differs from the pinned pilot manifest')
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'Manifest: {manifest_path}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--minimum-seconds', type=float, default=10)
    options = parser.parse_args()
    if not 0 < options.minimum_seconds <= 30:
        parser.error('minimum-seconds must be above zero and at most 30')
    prepare(options.output, options.minimum_seconds)
