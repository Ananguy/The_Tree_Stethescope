# 🌴 Wood Borer Acoustic Detection System

> **Acoustic Pest Detection & Monitoring System using IoT and Machine Learning**

---

## ⚠️ Hardware Dependency Notice (Important)

> [!IMPORTANT]
> **This repository contains the software suite** (the Machine Learning backend server, the IoT client script, and the real-time web dashboard) for a physical hardware-integrated device. 
> 
> While the software codebase is **100% complete and fully operational**, it is designed to run in conjunction with a physical hardware rig (Raspberry Pi, Piezoelectric vibration sensor, and LED status indicators). It cannot capture real live signals without the physical sensor and microphone hardware. 
> 
> *To allow recruiters and developers to test the software interface without physical hardware, we have archived simulated test scripts inside the `archive/` directory that can mimic device inputs.*

---

## 📌 Project Overview

Infestation by wood-boring pests (like the Red Palm Weevil) is a primary cause of crop loss in coconut plantations. By the time visual symptoms appear on the trunk, it is often too late to save the tree. 

This project solves this problem by using a **Piezoelectric vibration sensor** pressed against the tree trunk to listen to the micro-acoustic vibrations and chewing sounds of larvae inside the trunk. The captured signal is transmitted to a central machine learning server which classifies the tree state and updates a live web dashboard while turning on field LED alerts on the physical device itself.

---

## ⚙️ System Architecture & Data Flow

The system is split into two primary components: the **Edge Client (Raspberry Pi)** and the **Central Server (PC/Cloud)**.

```
       [ Raspberry Pi ]                                [ Central PC Server ]
┌───────────────────────────────┐               ┌─────────────────────────────────┐
│  Piezo Sensor -> USB Sound    │               │  Flask Server (app.py)          │
│               │               │               ├─────────────────────────────────┤
│  1. arecord captures 20s clip │               │  3. Tier 1: Silence Check       │
│               │               │               │  4. Tier 2: Loud Tap Filter     │
│  2. Send Base64 WAV via POST  ├──────────────>│  5. Tier 3: RandomForest (ML)   │
│               │               │               │     (Classifies 125 features)   │
│  7. Light up LED (Red/Blue)   │<──────────────┤  6. Send JSON response          │
└───────────────────────────────┘               └───────────────┬─────────────────┘
                                                                │ WebSockets (Socket.IO)
                                                                ▼
                                                ┌─────────────────────────────────┐
                                                │ Web Dashboard (templates/index) │
                                                │ - Live Listening Countdown      │
                                                │ - Pest Status & Remedies        │
                                                └─────────────────────────────────┘
```

### 🧠 The 3-Tier Classification Pipeline
To prevent false alarms from environmental noises (like wind, rain, woodpeckers, or human contact) and optimize computing power, the server implements a **3-Tier Analysis Pipeline**:
1. **Tier 1 (Silence Detection):** The server checks the Root Mean Square (RMS) energy. If it is below `0.0003` (near silence), the tree is immediately classified as **HEALTHY** without wasting power running ML inference.
2. **Tier 2 (Loud Tap Filter):** Human knocks or birds tapping on the trunk create high-amplitude spikes. If the audio has an RMS $> 0.02$ and peak amplitude $> 0.3$, it is filtered out as external noise and classified as **HEALTHY**.
3. **Tier 3 (RandomForest Classifier):** If the audio falls within the actual vibration range of wood-boring larvae, the server extracts **125 high-dimensional features** (MFCC means, MFCC standard deviations, spectral centroid, spectral bandwidth, spectral rolloff, zero-crossing rate, RMS energy, and Delta MFCCs). A trained RandomForest model classifies it as **CLEAN** (Healthy) or **INFECTED**.

---

## 🔌 Hardware Setup & Connections

To build the physical detector device, you will need:
* **Raspberry Pi** (Pi 3, 4, or Zero 2W running Raspberry Pi OS)
* **USB Sound Card / USB Microphone Adapter**
* **Piezoelectric Vibration Sensor** (attached to the sound card input)
* **Red LED** (Infestation indicator)
* **Green/Blue LED** (Healthy indicator)
* **Resistors (e.g., 220Ω - 1kΩ)**
* **Breadboard & jumper wires**

### Pin Connection Diagram (BCM Numbering)
| Component | Pi GPIO Pin | Physical Pin | Purpose |
|---|---|---|---|
| **Red LED** | `GPIO 22` | Pin 15 | Lights up when infestation is confirmed |
| **Blue/Green LED** | `GPIO 23` | Pin 16 | Lights up when tree is healthy |
| **Ground (GND)** | `GND` | Pin 14 or 6 | Common ground loop |
| **Piezo Microphone** | USB Port | USB | Captures acoustic tree vibrations |

---

## 📁 Repository Structure

* [app.py](file:///c:/prj/wood-borer-sound-detection-main/wood-borer-sound-detection-main/app.py) - Main Flask & Socket.IO server containing the 3-Tier classification API, dashboard endpoints, and threshold config.
* [detect.py](file:///c:/prj/wood-borer-sound-detection-main/wood-borer-sound-detection-main/detect.py) - The main Python script to run on the Raspberry Pi. Handles recording, server communication, and LED states.
* [train_model.py](file:///c:/prj/wood-borer-sound-detection-main/wood-borer-sound-detection-main/train_model.py) - Script that extracts the 125 features from raw WAV training data and trains/saves the RandomForest model.
* [test_leds.py](file:///c:/prj/wood-borer-sound-detection-main/wood-borer-sound-detection-main/test_leds.py) - Simple utility script to test LED wiring on the Pi.
* [requirements.txt](file:///c:/prj/wood-borer-sound-detection-main/wood-borer-sound-detection-main/requirements.txt) - Python package dependencies.
* `static/` & `templates/` - Styling and HTML layouts for the browser dashboard.
* `dataset train/` - Labeled clean vs infested audio recordings from coconut plantations.
* `archive/` - Archived legacy versions, systemd configs, and simulation scripts.

---

## 🚀 Getting Started

### 1. Central Server Setup (PC / Server)
Install the dependencies and run the server:
```bash
# Clone the repository and navigate inside
cd wood-borer-sound-detection-main

# Install dependencies
pip install -r requirements.txt

# Run the Flask App
python app.py
```
The server will boot and run on `http://localhost:5000` (it will also display your local LAN IP e.g., `10.xx.xx.xx:5000` which is needed for the Pi client).

### 2. Edge Device Setup (Raspberry Pi)
Log into your Raspberry Pi and perform the following:
```bash
# SSH into the Pi
ssh tree@arjun-pi.local

# Copy detect.py from development machine to Pi, then run it:
# (Replace server IP with your host machine's LAN IP)
python3 ~/detect.py
```
When `detect.py` starts:
1. It signals the server, causing the web dashboard to trigger a **"Listening..." 20s progress countdown**.
2. It records for 20 seconds.
3. The server classifies the audio and replies.
4. The Pi turns on either the **Red LED** (Infested) or **Blue/Green LED** (Healthy) to give instant in-field feedback.

---

## 📊 Web Dashboard

The web dashboard is fully dynamic and includes:
* **Live Indicators:** An interactive pulse overlay and progress bar showing when the device is actively listening.
* **Results log:** Real-time updates showing recent test records with match metrics (RMS, peak, confidence levels).
* **Remedy Recommendations:** If an infestation is detected, the UI dynamically displays a **Recommended Treatment Card** detailing agricultural steps (e.g., mechanical removal of larvae, sealing wounds, and neem oil bark sprays) to save the plantation.

---

## 🏆 Research Foundation
This project's acoustic modeling is inspired by the research paper:
> **"The Tree Stethoscope"** by Anan M Binoj
> *Abstract: Capturing acoustic emissions of wood-boring larvae using cost-effective piezoelectric nodes, combined with Mel-Spectrogram feature extraction and deep learning models on resource-constrained microcomputers.*
