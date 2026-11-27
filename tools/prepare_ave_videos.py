"""Fetch original AVE clips and their independent event labels for KoBi playback tests."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import struct
import time
import zipfile
import zlib

import requests

MIRROR = 'https://huggingface.co/datasets/UnFaZeD07/AVE-Dataset/resolve/a75b5ce69a55b1fae01b92a3fee83a057f820ae7/'
LABELS = 'https://raw.githubusercontent.com/YapengTian/AVE-ECCV18/93f843fed72fb17394df76330df958b0c2dbde76/data/Annotations.txt'
POSITIVE = 'Baby cry, infant cry'
CONTROLS = {'Bark', 'Cat', 'Frying (food)', 'Toilet flush', 'Male speech, man speaking', 'Female speech, woman speaking'}


def lines(url):
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return response.text.splitlines()


def selection():
    annotations = set(lines(LABELS))
    selected = []
    for split in ('test', 'val'):
        counts = Counter()
        for line in lines(MIRROR + split + 'Set.txt'):
            label, key, _, start, end = line.split('&')
            if label != POSITIVE and not (split == 'test' and label in CONTROLS and counts[label] < 3):
                continue
            if line not in annotations:
                raise ValueError('Annotation differs from the authors: ' + key)
            selected.append(dict(id=key, split=split, label=label, start=int(start), end=int(end)))
            counts[label] += 1
    if len(selected) != 34 or len({r['id'] for r in selected}) != len(selected):
        raise ValueError('Unexpected AVE selection')
    return selected


def byte_range(span):
    url = MIRROR + 'videos.zip?range=' + span
    for attempt in range(3):
        try:
            with requests.get(url, headers={'Range':'bytes='+span}, stream=True, timeout=45) as r:
                r.raise_for_status()
                if r.status_code != 206:
                    raise ValueError('Expected a byte-range response')
                bounds, size = r.headers['Content-Range'].split(' ')[1].split('/')
                start, end = map(int, bounds.split('-'))
                data = r.content
                if len(data) != end-start+1 or (not span.startswith('-') and bounds != span):
                    raise ValueError('Incomplete archive range')
                return start, data
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(1+attempt)


def prepare(folder):
    clips = folder/'clips'
    clips.mkdir(parents=True, exist_ok=True)
    records = selection()
    start, tail = byte_range('-2097152')
    with zipfile.ZipFile(io.BytesIO(tail)) as archive:
        index = {Path(i.filename).stem:i for i in archive.infolist() if i.filename.endswith('.mp4')}

    def download(row):
        info = index[row['id']]
        target = clips/(row['id']+'.mp4')
        data = target.read_bytes() if target.exists() else b''
        if len(data) != info.file_size or zlib.crc32(data) != info.CRC:
            offset = start + info.header_offset
            _, record = byte_range(f'{offset}-{offset+info.compress_size+1023}')
            if record[:4] != b'PK\x03\x04':
                raise ValueError('Invalid archive offset: '+row['id'])
            h = 30 + sum(struct.unpack('<HH',record[26:30]))
            payload = record[h:h+info.compress_size]
            if info.compress_type not in (0,8):
                raise ValueError('Unsupported ZIP compression')
            data = zlib.decompress(payload,-15) if info.compress_type == 8 else payload
            if len(data) != info.file_size or zlib.crc32(data) != info.CRC:
                raise ValueError('Corrupt media: '+row['id'])
            target.write_bytes(data)
        return dict(row, sha256=hashlib.sha256(data).hexdigest())

    with ThreadPoolExecutor(max_workers=4) as pool:
        manifest = list(pool.map(download,records))
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(len(manifest),'original AVE videos')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    prepare(parser.parse_args().folder)
