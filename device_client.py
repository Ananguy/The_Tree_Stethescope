#!/usr/bin/env python3
"""
Simple Raspberry Pi device client.
- Continuously records short clips via `arecord`.
- Computes RMS to detect a vibration event.
- On event: either extracts MFCC features (if librosa installed) and POSTs JSON `features`,
  or sends the WAV as base64 in JSON `audio_base64`.

Usage:
  python3 device_client.py --server http://<SERVER_IP>:5000 --device-id pi-01 \
     --arecord-device plughw:3,0 --threshold 500

Requirements on Pi:
  pip3 install requests
  (optional) pip3 install librosa numpy soundfile

"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
import wave
import struct
from pathlib import Path

try:
    import requests
except Exception:
    print('Please install requests: pip3 install requests')
    raise

try:
    import librosa
except Exception:
    librosa = None

# ---------- helpers ----------

def record_clip(path, device, rate, channels, duration):
    cmd = ['arecord', '-D', device, '-f', 'S16_LE', '-r', str(rate), '-c', str(channels), '-d', str(duration), path]
    subprocess.run(cmd, check=True)


def compute_rms(wav_path):
    try:
        with wave.open(wav_path, 'rb') as wf:
            n_frames = wf.getnframes()
            frames = wf.readframes(n_frames)
            sampwidth = wf.getsampwidth()
            if sampwidth != 2:
                # only handling 16-bit
                return 0.0
            count = n_frames * wf.getnchannels()
            fmt = '<%dh' % count
            shorts = struct.unpack(fmt, frames)
            # compute RMS
            ssum = 0.0
            for s in shorts:
                ssum += (s / 32768.0) ** 2
            mean = ssum / float(len(shorts)) if shorts else 0.0
            rms = (mean ** 0.5) * 32768.0
            return rms
    except Exception as e:
        print('compute_rms error:', e)
        return 0.0


def extract_features_librosa(wav_path):
    if not librosa:
        return None
    try:
        y, sr = librosa.load(wav_path, sr=None, mono=True)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=40)
        means = list(mfcc.mean(axis=1))
        return [float(x) for x in means]
    except Exception as e:
        print('librosa feature extraction failed:', e)
        return None


def send_features(server, device_id, features=None, wav_b64=None, timestamp=None):
    url = server.rstrip('/') + '/api/receive-device-data'
    payload = {
        'device_id': device_id,
        'timestamp': timestamp or time.strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    if features is not None:
        payload['features'] = features
    elif wav_b64 is not None:
        payload['audio_base64'] = wav_b64
    else:
        return False

    try:
        r = requests.post(url, json=payload, timeout=10)
        print('POST', r.status_code, r.text)
        return r.ok
    except Exception as e:
        print('POST error:', e)
        return False

# ---------- main loop ----------

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--server', required=True)
    p.add_argument('--device-id', default='pi-device')
    p.add_argument('--arecord-device', default='plughw:3,0')
    p.add_argument('--rate', type=int, default=44100)
    p.add_argument('--channels', type=int, default=1)
    p.add_argument('--duration', type=float, default=1.0, help='seconds per sample')
    p.add_argument('--threshold', type=float, default=500.0, help='RMS threshold to detect vibration')
    p.add_argument('--min-interval', type=float, default=2.0, help='seconds between events')
    args = p.parse_args()

    print('Device client starting; server=', args.server)
    print('arecord device=', args.arecord_device)

    last_event = 0

    tmpdir = Path(tempfile.mkdtemp(prefix='pi_rec_'))
    try:
        while True:
            tmpfile = tmpdir / ('clip.wav')
            try:
                record_clip(str(tmpfile), args.arecord_device, args.rate, args.channels, args.duration)
            except subprocess.CalledProcessError as e:
                print('arecord failed:', e)
                time.sleep(1)
                continue

            rms = compute_rms(str(tmpfile))
            # print('rms=', rms)
            if rms >= args.threshold and (time.time() - last_event) >= args.min_interval:
                print('Vibration detected! rms=', rms)
                last_event = time.time()

                # try to extract features locally (preferred)
                features = None
                if librosa:
                    features = extract_features_librosa(str(tmpfile))

                if features:
                    print('Sending features length=', len(features))
                    send_features(args.server, args.device_id, features=features)
                else:
                    # send wav as base64
                    with open(tmpfile, 'rb') as f:
                        b = base64.b64encode(f.read()).decode('ascii')
                    print('Sending wav base64, size=', len(b))
                    send_features(args.server, args.device_id, wav_b64=b)

            # small sleep to avoid tight loop
            time.sleep(0.05)
    finally:
        try:
            shutil.rmtree(tmpdir)
        except Exception:
            pass

if __name__ == '__main__':
    main()
