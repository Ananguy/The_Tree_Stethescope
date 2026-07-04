#!/usr/bin/env python3
"""
Wood Borer Detection - Main Raspberry Pi Edge Client

Records audio from the piezoelectric vibration sensor, transmits it to the central
ML server for 3-tier classification, and controls status LEDs based on the verdict.

Usage:
  python3 detect.py --server http://<SERVER_IP>:5000 --device-id pi-01
"""

import sys
import time
import base64
import argparse
import tempfile
import shutil
import subprocess
from pathlib import Path

# Try importing RPi.GPIO (specific to Raspberry Pi hardware)
try:
    import RPi.GPIO as GPIO
except ImportError:
    GPIO = None

# Try importing requests for API communication
try:
    import requests
except ImportError:
    print("Error: 'requests' module not found. Please install it using: pip3 install requests")
    sys.exit(1)

# ---- DEFAULT HARDWARE CONFIG ----
# LED GPIO Pins (BCM Numbering)
LED_RED = 22      # GPIO 22 (Physical Pin 15) -> INFECTED status
LED_GREEN = 23    # GPIO 23 (Physical Pin 16) -> HEALTHY status

def record_audio(path, device, rate, channels, duration):
    """
    Record raw audio clip from the Piezoelectric sensor using arecord.
    """
    cmd = [
        'arecord',
        '-D', device,
        '-f', 'S16_LE',
        '-r', str(rate),
        '-c', str(channels),
        '-d', str(int(duration)),
        path
    ]
    print(f"[Record] Capturing {duration}s clip on device {device}...")
    subprocess.run(cmd, check=True)

def set_led(status):
    """
    Control GPIO LEDs to give instant visual feedback.
    """
    if GPIO is None:
        print(f"[Hardware Alert] GPIO not available. LED state would be: {status}")
        return

    GPIO.output(LED_RED, GPIO.LOW)
    GPIO.output(LED_GREEN, GPIO.LOW)

    if status == 'INFECTED':
        GPIO.output(LED_RED, GPIO.HIGH)
        print("🟢 LED State: RED (Active Pest Infestation Detected!)")
    elif status == 'HEALTHY':
        GPIO.output(LED_GREEN, GPIO.HIGH)
        print("🟢 LED State: BLUE/GREEN (Tree is Healthy)")

def setup_gpio():
    """
    Initialize GPIO settings on the Raspberry Pi.
    """
    if GPIO is None:
        print("[Hardware Setup] Running in software-only mode (RPi.GPIO not found).")
        return

    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(LED_RED, GPIO.OUT)
    GPIO.setup(LED_GREEN, GPIO.OUT)
    GPIO.output(LED_RED, GPIO.LOW)
    GPIO.output(LED_GREEN, GPIO.LOW)

def cleanup_gpio():
    """
    Clean up GPIO pins upon exiting.
    """
    if GPIO is not None:
        GPIO.output(LED_RED, GPIO.LOW)
        GPIO.output(LED_GREEN, GPIO.LOW)
        GPIO.cleanup()
        print("[Hardware Cleanup] GPIO pins reset successfully.")

def main():
    parser = argparse.ArgumentParser(description="Wood Borer Detection Raspberry Pi Edge Client")
    parser.add_argument('--server', default='http://10.66.55.88:5000', help='LAN address of the central PC server')
    parser.add_argument('--device-id', default='pi-01', help='Unique identifier for this edge device')
    parser.add_argument('--arecord-device', default='plughw:3,0', help='ALSA device name for the Piezo sensor')
    parser.add_argument('--rate', type=int, default=44100, help='Audio sampling rate in Hz')
    parser.add_argument('--channels', type=int, default=1, help='Number of audio channels (1 for Mono)')
    parser.add_argument('--duration', type=int, default=20, help='Recording clip length in seconds')
    args = parser.parse_args()

    print("\n==========================================")
    print("🌴 WOOD BORER DETECTION - PI CLIENT STARTING")
    print(f"Device ID:      {args.device_id}")
    print(f"Server Target:  {args.server}")
    print(f"Sensor Device:  {args.arecord_device}")
    print("==========================================\n")

    setup_gpio()

    # Notify server that the device is now recording/listening (starts web countdown overlay)
    print("[Sync] Notifying central server that recording is starting...")
    try:
        r_notify = requests.post(
            f"{args.server.rstrip('/')}/api/device-listening",
            json={'device_id': args.device_id},
            timeout=5
        )
        if r_notify.ok:
            print("[Sync] Server acknowledged listening state.")
    except Exception as e:
        print(f"[Sync Warning] Could not notify server: {e}")

    # Set up temp dir for local audio storage
    tmpdir = Path(tempfile.mkdtemp(prefix='pi_rec_'))
    wav_path = tmpdir / 'clip.wav'

    try:
        # 1. Record audio
        record_audio(str(wav_path), args.arecord_device, args.rate, args.channels, args.duration)

        # 2. Encode to Base64
        print("[Payload] Encoding audio data...")
        with open(wav_path, 'rb') as f:
            audio_b64 = base64.b64encode(f.read()).decode('ascii')

        # 3. Transmit payload to Server for analysis
        payload = {
            'device_id': args.device_id,
            'audio_base64': audio_b64,
            'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ')
        }
        
        print("[Transmit] Sending audio payload to server for Machine Learning analysis...")
        response = requests.post(
            f"{args.server.rstrip('/')}/api/receive-device-data",
            json=payload,
            timeout=35
        )

        if response.ok:
            result = response.json().get('result', {})
            status = result.get('infection_status', 'UNKNOWN')
            confidence = result.get('match_percentage', 0.0)
            method = result.get('classification_method', 'N/A')
            
            print(f"\n[Verdict] State: {status} | Match: {confidence:.2f}% | Method: {method}")
            set_led(status)
            
            print("\nResult locked on device. Press ENTER to clear LEDs and shutdown...")
            input()
        else:
            print(f"\n[Error] Server rejected request with status code {response.status_code}: {response.text}")

    except KeyboardInterrupt:
        print("\n[Exit] User interrupted execution. Shutting down...")
    except subprocess.CalledProcessError as e:
        print(f"\n[Error] 'arecord' utility failed. Check soundcard connection: {e}")
    except Exception as e:
        print(f"\n[Error] System error encountered: {e}")
    finally:
        cleanup_gpio()
        try:
            shutil.rmtree(tmpdir)
        except Exception:
            pass

if __name__ == '__main__':
    main()
