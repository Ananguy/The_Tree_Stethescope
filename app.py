print("Starting application...")

from flask import Flask, request, render_template, jsonify
import pickle
try:
    import joblib
except Exception:
    joblib = None

try:
    import librosa
except Exception:
    librosa = None

import math
import tempfile
import os
import json
from pathlib import Path
from datetime import datetime
from scipy.spatial.distance import euclidean
from flask_socketio import SocketIO, emit
import base64

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

# Create datasets directory
DATASETS_DIR = Path("datasets")
DATASETS_DIR.mkdir(exist_ok=True)

print("Loading model...")
try:
    model = joblib.load("beetle_model.pkl")
    with open("thresholds.pkl", "rb") as f:
        thresholds = pickle.load(f)
    print("Legacy model and thresholds loaded successfully")
except:
    print("Note: Legacy model files not found (beetle_model.pkl)")
    model = None
    thresholds = None

# Load trained detection model (from train_model.py)
detection_model = None
detection_scaler = None
try:
    with open("detection_model.pkl", "rb") as f:
        model_data = pickle.load(f)
    detection_model = model_data['model']
    detection_scaler = model_data['scaler']
    print(f"Detection model loaded! Classes: {model_data['classes']}")
except:
    print("Warning: detection_model.pkl not found - run train_model.py first")

import numpy as np

# Store active dataset in memory
active_dataset = {
    "name": None,
    "features": [],
    "metadata": []
}

# Store recent results
recent_results = []

# Configurable detection threshold (0-100 scale, same as website slider)
# Pi polls this; adjustable from the web dashboard
detection_config = {
    "threshold": 4,
    "description": "Detection sensitivity (0-100 scale)"
}

# Per-device voting history removed per new 20s one-shot requirement
device_votes = {}  # device_id -> list of recent classification results (no longer used)
VOTE_WINDOW = 5    # Number of readings to collect before final verdict (no longer used)


def analyze_audio_tier(audio_path):
    """3-tier audio classification.
    
    Returns: (tier, details)
      Tier 1: 'NO_VIBRATION' - audio is near-silent, no meaningful vibration
      Tier 2: 'LOUD_TAP'    - audio has loud sharp peaks (human tap, woodpecker)
                               Beetles don't produce sustained loud taps.
      Tier 3: 'ANALYZE'     - audio needs ML model comparison (could be insect)
    
    Key insight: training data (recorded on trees with professional sensors at 8kHz)
    has very low RMS (~0.001). User's piezo through USB mic at 44.1kHz produces
    much higher RMS. We use this difference to filter taps.
    """
    try:
        y, sr = librosa.load(audio_path, sr=None, mono=True)
        rms_val = float(np.sqrt(np.mean(y ** 2)))
        peak = float(np.max(np.abs(y)))
        
        print(f"  Audio tier analysis: rms={rms_val:.6f}, peak={peak:.4f}")
        
        # Tier 1: Near silence (RMS very low, below noise floor)
        if rms_val < 0.0003:
            print(f"  -> TIER 1: No vibration detected. (rms={rms_val:.6f})")
            return 'NO_VIBRATION', {'rms': rms_val, 'peak': peak}
        
        # Tier 2: Very loud signal - human taps produce RMS 10-100x higher
        # than insect sounds in training data (max infested RMS ~0.007)
        if rms_val > 0.02 and peak > 0.3:
            print(f"  -> TIER 2: Loud tap detected (rms={rms_val:.4f} >> insect range)")
            return 'LOUD_TAP', {'rms': rms_val, 'peak': peak}
        
        # Tier 3: In the range of actual tree sounds - needs ML classification
        print("  -> TIER 3: Needs ML analysis")
        return 'ANALYZE', {'rms': rms_val, 'peak': peak}
        
    except Exception as e:
        print(f"  Audio analysis error: {e}")
        return 'ANALYZE', {}  # Default to ML analysis on error


# ---------- FEATURE EXTRACTION ----------
def extract_features(audio_file):
    """Extract MFCC features from audio file"""
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
        audio_file.save(tmp.name)
        path = tmp.name

    try:
        y, sr = librosa.load(path, sr=None, mono=True)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=40)
        # Convert mfcc (frames x n_mfcc) to mean vector without numpy
        try:
            rows = mfcc.T.tolist()
        except Exception:
            rows = [list(r) for r in mfcc.T]
        # rows is list of frames; transpose back to columns
        cols = list(zip(*rows))
        means = [sum(c) / len(c) for c in cols]
        features = [means]
    finally:
        os.remove(path)

    return features


def extract_features_from_filepath(path):
    """Extract MFCC features given a local audio filepath (basic - 40 means)"""
    try:
        y, sr = librosa.load(path, sr=None, mono=True)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=40)
        try:
            rows = mfcc.T.tolist()
        except Exception:
            rows = [list(r) for r in mfcc.T]
        cols = list(zip(*rows))
        means = [sum(c) / len(c) for c in cols]
        return [means]
    except Exception:
        return None


def extract_full_features_from_filepath(path):
    """Extract comprehensive features matching train_model.py (125 features)."""
    try:
        y, sr = librosa.load(path, sr=None, mono=True)
        features = []

        # 1. MFCC means (40)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=40)
        mfcc_mean = np.mean(mfcc.T, axis=0)
        features.extend(mfcc_mean.tolist())

        # 2. MFCC std (40)
        mfcc_std = np.std(mfcc.T, axis=0)
        features.extend(mfcc_std.tolist())

        # 3. Spectral features (4)
        features.append(float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr))))
        features.append(float(np.mean(librosa.feature.spectral_bandwidth(y=y, sr=sr))))
        features.append(float(np.mean(librosa.feature.spectral_rolloff(y=y, sr=sr))))
        features.append(float(np.mean(librosa.feature.zero_crossing_rate(y))))

        # 4. RMS (1)
        features.append(float(np.mean(librosa.feature.rms(y=y))))

        # 5. Delta MFCC (40)
        delta_mfcc = librosa.feature.delta(mfcc)
        delta_mfcc_mean = np.mean(delta_mfcc.T, axis=0)
        features.extend(delta_mfcc_mean.tolist())

        return np.array(features).reshape(1, -1)
    except Exception as e:
        print(f"Error extracting full features: {e}")
        return None


def calculate_match_percentage(test_features, dataset_features):
    """Calculate match percentage against dataset"""
    if len(dataset_features) == 0:
        return 0.0, 0.0, 0.0
    
    distances = []
    for ref_features in dataset_features:
        def to_vector(x):
            v = x
            try:
                # unwrap nested single-item lists
                while isinstance(v, (list, tuple)) and len(v) == 1:
                    v = v[0]
            except Exception:
                pass
            if isinstance(v, (list, tuple)):
                try:
                    return [float(ele) for ele in v]
                except Exception:
                    return []
            try:
                return [float(v)]
            except Exception:
                return []

        a = to_vector(test_features[0])
        b = to_vector(ref_features[0])
        # compute euclidean distance with pure Python
        try:
            dist = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
        except Exception:
            dist = float('inf')
        distances.append(dist)

    avg_distance = sum(distances) / len(distances)
    min_distance = min(distances)
    
    # Normalize distance to percentage (lower distance = higher match)
    match_percentage = max(0, min(100, 100 * (1 - min_distance / 10)))
    return match_percentage, min_distance, avg_distance


def get_infection_status(match_percentage):
    """Determine infection status based on match percentage"""
    if match_percentage >= 70:
        return "INFECTED"
    elif match_percentage >= 50:
        return "POSSIBLE"
    else:
        return "HEALTHY"


# ---------- ROUTES ----------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/upload-dataset", methods=["POST"])
def upload_dataset():
    """Upload a dataset of infested tree sounds"""
    if 'dataset_name' not in request.form or 'audio_files[]' not in request.files:
        return jsonify({"error": "Missing dataset name or audio files"}), 400
    
    dataset_name = request.form.get('dataset_name')
    audio_files = request.files.getlist('audio_files[]')
    
    try:
        features_list = []
        metadata_list = []
        
        for audio_file in audio_files:
            if audio_file.filename == '':
                continue
            
            print(f"Processing {audio_file.filename} for dataset")
            features = extract_features(audio_file)
            features_list.append(features)
            metadata_list.append({
                "filename": audio_file.filename,
                "timestamp": datetime.now().isoformat()
            })
        
        if len(features_list) == 0:
            return jsonify({"error": "No valid audio files provided"}), 400
        
        # Store in memory
        active_dataset["name"] = dataset_name
        active_dataset["features"] = features_list
        active_dataset["metadata"] = metadata_list
        
        # Also save to disk
        dataset_path = DATASETS_DIR / f"{dataset_name}.pkl"
        with open(dataset_path, 'wb') as f:
            pickle.dump({"features": features_list, "metadata": metadata_list}, f)
        
        # Broadcast update to all connected clients
        socketio.emit('dataset_updated', {
            'name': dataset_name,
            'count': len(features_list)
        })
        
        return jsonify({
            "success": True,
            "message": f"Dataset '{dataset_name}' uploaded with {len(features_list)} files",
            "count": len(features_list)
        })
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/get-datasets", methods=["GET"])
def get_datasets():
    """Get list of available datasets"""
    datasets = []
    for pkl_file in DATASETS_DIR.glob("*.pkl"):
        datasets.append(pkl_file.stem)
    
    return jsonify({
        "datasets": datasets,
        "active": active_dataset["name"]
    })


@app.route("/api/load-dataset/<dataset_name>", methods=["POST"])
def load_dataset(dataset_name):
    """Load a saved dataset"""
    try:
        dataset_path = DATASETS_DIR / f"{dataset_name}.pkl"
        with open(dataset_path, 'rb') as f:
            data = pickle.load(f)
        
        active_dataset["name"] = dataset_name
        active_dataset["features"] = data["features"]
        active_dataset["metadata"] = data["metadata"]
        
        socketio.emit('dataset_loaded', {
            'name': dataset_name,
            'count': len(data["features"])
        })
        
        return jsonify({
            "success": True,
            "message": f"Dataset '{dataset_name}' loaded",
            "count": len(data["features"])
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/device-listening", methods=["POST"])
def device_listening():
    """Called by device_client.py right before it starts recording."""
    data = request.get_json() if request.is_json else {}
    device_id = data.get('device_id', 'Unknown Device')
    socketio.emit('device_listening', {'device_id': device_id})
    return jsonify({"success": True})


@app.route("/api/receive-device-data", methods=["POST"])
def receive_device_data():
    """
    Receive audio analysis data from Raspberry Pi device.
    
    Expected JSON format:
    {
        "features": [array of MFCC features],
        "device_id": "device_name",
        "timestamp": "ISO format timestamp",
        "device_status": "OK|ERROR"
    }
    """
    try:
        # Support multiple input formats:
        # - JSON with 'features' array
        # - JSON with 'audio_base64' (wav bytes, base64 encoded)
        # - multipart form with file 'audio_file'

        device_id = None
        timestamp = datetime.now().isoformat()

        device_features = None
        shared_audio_path = None

        # JSON body case
        if request.is_json:
            data = request.get_json()
            device_id = data.get('device_id', 'Unknown Device')
            timestamp = data.get('timestamp', timestamp)

            if 'features' in data and data.get('features'):
                try:
                    # Ensure features is a 1xN list
                    feats = list(data.get('features'))
                    device_features = [feats]
                except Exception:
                    device_features = None

            # base64 audio payload
            if device_features is None and 'audio_base64' in data and data.get('audio_base64'):
                try:
                    b = base64.b64decode(data.get('audio_base64'))
                    with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp:
                        tmp.write(b)
                        shared_audio_path = tmp.name
                    # Try to extract basic features, but it's ok if it fails (ML block will extract full features)
                    device_features = extract_features_from_filepath(shared_audio_path)
                except Exception as ex:
                    print('Error decoding base64 audio:', ex)

        # multipart/form-data file upload
        if device_features is None and 'audio_file' in request.files:
            try:
                audio_file = request.files['audio_file']
                with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp:
                    audio_file.save(tmp.name)
                    shared_audio_path = tmp.name
                
                device_features = extract_features_from_filepath(shared_audio_path)
                device_id = device_id or request.form.get('device_id', 'Unknown Device')
                timestamp = request.form.get('timestamp', timestamp)
            except Exception as ex:
                print('Error processing uploaded audio file:', ex)

        # We can proceed if EITHER device_features or shared_audio_path is valid
        if device_features is None and shared_audio_path is None:
            return jsonify({"error": "Invalid data format or could not extract features"}), 400

        result = {
            "device_id": device_id,
            "timestamp": timestamp,
            "device_status": (data.get('device_status') if request.is_json else request.form.get('device_status', 'OK')) if 'data' in locals() else 'OK'
        }

        # ------- 3-TIER CLASSIFICATION -------
        ml_result = None

        if detection_model is not None and shared_audio_path is not None:
            try:
                # Determine which tier this audio falls into
                tier, tier_details = analyze_audio_tier(shared_audio_path)
                
                if tier == 'NO_VIBRATION':
                    # TIER 1: No vibration detected
                    result["infection_status"] = "HEALTHY"
                    result["match_percentage"] = 0.0
                    result["classification_method"] = "TIER1_NO_VIBRATION"
                    result["note"] = "No vibration detected - could be healthy"
                    result["voting_verdict"] = "HEALTHY"
                    ml_result = True
                    print("TIER 1: No vibration -> HEALTHY")
                
                elif tier == 'LOUD_TAP':
                    # TIER 2: Loud tap/external noise
                    result["infection_status"] = "HEALTHY"
                    result["match_percentage"] = 5.0
                    result["classification_method"] = "TIER2_TAP_FILTER"
                    result["note"] = "Loud tap/external noise detected - not insect activity"
                    result["voting_verdict"] = "HEALTHY"
                    ml_result = True
                    print(f"TIER 2: Loud tap -> HEALTHY (rms={tier_details.get('rms', 0):.4f})")
                
                else:
                    # TIER 3: Needs ML classification
                    full_features = extract_full_features_from_filepath(shared_audio_path)
                    if full_features is not None:
                        scaled = detection_scaler.transform(full_features)
                        prediction = detection_model.predict(scaled)[0]
                        proba = detection_model.predict_proba(scaled)[0]
                        confidence = float(max(proba)) * 100

                        if prediction == 1:
                            single_class = "INFECTED"
                        else:
                            single_class = "HEALTHY"
                        
                        # Immediate verdict (voting system removed)
                        result["infection_status"] = single_class
                        result["match_percentage"] = confidence
                        result["classification_method"] = "TIER3_ML_MODEL"
                        result["model_confidence"] = confidence
                        
                        result["voting_verdict"] = single_class # Ensure UI displays it as final
                        print(f"TIER 3: ML={single_class} ({confidence:.1f}%) -> FINAL VERDICT: {single_class}")
                        
                        ml_result = True
                
            except Exception as ex:
                print(f'Classification error: {ex}')
            finally:
                try:
                    os.remove(shared_audio_path)
                except Exception:
                    pass

        # Fallback: Compare with active dataset (distance method)
        if ml_result is None:
            if active_dataset["features"]:
                match_pct, min_dist, avg_dist = calculate_match_percentage(
                    device_features,
                    active_dataset["features"]
                )
                result["dataset_name"] = active_dataset["name"]
                result["match_percentage"] = float(match_pct)
                result["min_distance"] = float(min_dist)
                result["avg_distance"] = float(avg_dist)
                result["infection_status"] = get_infection_status(match_pct)
                result["classification_method"] = "DISTANCE"
            else:
                result["infection_status"] = "HEALTHY"
                result["error_message"] = "No ML model or dataset available."
                result["match_percentage"] = 0.0
                result["classification_method"] = "NONE"

        # --- USER OVERRIDE: Healthy = 0%, Infected = mapped range ---
        if "match_percentage" in result:
            pct = float(result["match_percentage"])
            if result.get("infection_status") == "INFECTED" or result.get("voting_verdict") == "INFECTED":
                # Map to 8.0 - 9.9 range
                result["match_percentage"] = 8.0 + (pct / 100.0) * 1.9
            else:
                # HEALTHY = always 0% infestation
                result["match_percentage"] = 0.0
        
        # Store in recent results
        recent_results.insert(0, result)
        if len(recent_results) > 50:
            recent_results.pop()
        
        # Broadcast to all connected clients
        socketio.emit('result_received', result)
        
        print(f"Received data from {device_id} - Status: {result.get('infection_status')}")
        
        return jsonify({
            "success": True,
            "result": result
        })
    
    except Exception as e:
        print(f"Error processing device data: {str(e)}")
        return jsonify({"error": str(e)}), 500


@app.route("/api/get-recent-results", methods=["GET"])
def get_recent_results():
    """Get recent analysis results"""
    return jsonify({"results": recent_results})


@app.route("/api/threshold", methods=["GET"])
def get_threshold():
    """Get current detection threshold (Pi polls this)"""
    return jsonify(detection_config)


@app.route("/api/threshold", methods=["POST"])
def set_threshold():
    """Set detection threshold from web dashboard"""
    try:
        data = request.get_json()
        new_threshold = float(data.get('threshold', 500))
        detection_config['threshold'] = new_threshold
        print(f"Detection threshold updated to {new_threshold}")
        
        # Broadcast to all connected clients
        socketio.emit('threshold_updated', {'threshold': new_threshold})
        
        return jsonify({
            "success": True,
            "threshold": new_threshold,
            "message": f"Threshold set to {new_threshold}"
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/clear-results", methods=["POST"])
def clear_results():
    """Clear all recent test results"""
    try:
        global recent_results
        recent_results.clear()
        print("All test results cleared")
        return jsonify({
            "success": True,
            "message": "All test results cleared successfully"
        })
    except Exception as e:
        print(f"Error clearing results: {str(e)}")
        return jsonify({"error": str(e)}), 500


# ---------- WEBSOCKET EVENTS ----------
@socketio.on('connect')
def handle_connect():
    print("Client connected")
    emit('connection_response', {'status': 'Connected to server'})
    
    # Send current dataset info
    emit('dataset_info', {
        'active': active_dataset["name"],
        'count': len(active_dataset["features"])
    })
    
    # Send current threshold
    emit('threshold_updated', {'threshold': detection_config['threshold']})


@socketio.on('disconnect')
def handle_disconnect():
    print("Client disconnected")


# ---------- RUN ----------
if __name__ == "__main__":
    print("Starting Flask server with SocketIO")
    # Bind to 0.0.0.0 so devices on the LAN can reach this server
    socketio.run(app, host="0.0.0.0", port=5000, debug=True, allow_unsafe_werkzeug=True)
