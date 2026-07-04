#!/usr/bin/env python3
"""
Train a RandomForest classifier to detect wood-boring insects from vibration audio.
Uses MFCC features extracted from the TreeVibes dataset.

Usage: python train_model.py
"""

import os
import sys
import pickle
import librosa
import numpy as np
from pathlib import Path
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.model_selection import cross_val_score, StratifiedKFold
from sklearn.metrics import classification_report, confusion_matrix, accuracy_score
from sklearn.preprocessing import StandardScaler


# ---------- CONFIG ----------
BASE_DIR = Path(__file__).parent
CLEAN_DIR = BASE_DIR / "dataset train" / "clean"
INFESTED_DIR = BASE_DIR / "dataset train" / "infested"
OUTPUT_MODEL = BASE_DIR / "detection_model.pkl"
N_MFCC = 40  # Must match app.py feature extraction


# ---------- FEATURE EXTRACTION ----------
def extract_features(filepath, n_mfcc=N_MFCC):
    """Extract comprehensive audio features from a WAV file."""
    try:
        y, sr = librosa.load(str(filepath), sr=None, mono=True)

        features = []

        # 1. MFCC means (40 features)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=n_mfcc)
        mfcc_mean = np.mean(mfcc.T, axis=0)
        features.extend(mfcc_mean)

        # 2. MFCC standard deviations (40 features) — captures variability
        mfcc_std = np.std(mfcc.T, axis=0)
        features.extend(mfcc_std)

        # 3. Spectral features (4 features)
        spectral_centroid = np.mean(librosa.feature.spectral_centroid(y=y, sr=sr))
        spectral_bandwidth = np.mean(librosa.feature.spectral_bandwidth(y=y, sr=sr))
        spectral_rolloff = np.mean(librosa.feature.spectral_rolloff(y=y, sr=sr))
        zero_crossing_rate = np.mean(librosa.feature.zero_crossing_rate(y))
        features.extend([spectral_centroid, spectral_bandwidth, spectral_rolloff, zero_crossing_rate])

        # 4. RMS energy (1 feature)
        rms = np.mean(librosa.feature.rms(y=y))
        features.append(rms)

        # 5. Delta MFCC (rate of change) — 40 features
        delta_mfcc = librosa.feature.delta(mfcc)
        delta_mfcc_mean = np.mean(delta_mfcc.T, axis=0)
        features.extend(delta_mfcc_mean)

        return np.array(features)
    except Exception as e:
        print(f"  Error processing {filepath}: {e}")
        return None


def extract_mfcc_only(filepath, n_mfcc=N_MFCC):
    """Extract ONLY MFCC means (matches app.py's extract_features for compatibility)."""
    try:
        y, sr = librosa.load(str(filepath), sr=None, mono=True)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=n_mfcc)
        return np.mean(mfcc.T, axis=0)
    except Exception as e:
        print(f"  Error: {e}")
        return None


# ---------- LOAD DATASET ----------
def load_dataset():
    """Load all audio files and extract features."""
    X = []
    y = []
    filenames = []

    # Load clean files (label = 0)
    clean_files = sorted(CLEAN_DIR.glob("*.wav"))
    print(f"Loading {len(clean_files)} CLEAN files...")
    for i, fp in enumerate(clean_files):
        features = extract_features(fp)
        if features is not None:
            X.append(features)
            y.append(0)
            filenames.append(fp.name)
        if (i + 1) % 10 == 0:
            print(f"  Processed {i+1}/{len(clean_files)}")

    # Load infested files (label = 1)
    infested_files = sorted(INFESTED_DIR.glob("*.wav"))
    print(f"Loading {len(infested_files)} INFESTED files...")
    for i, fp in enumerate(infested_files):
        features = extract_features(fp)
        if features is not None:
            X.append(features)
            y.append(1)
            filenames.append(fp.name)
        if (i + 1) % 20 == 0:
            print(f"  Processed {i+1}/{len(infested_files)}")

    return np.array(X), np.array(y), filenames


# ---------- TRAIN ----------
def train_model(X, y):
    """Train and evaluate the classifier."""

    # Scale features
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # RandomForest with optimized params
    rf = RandomForestClassifier(
        n_estimators=300,
        max_depth=None,
        min_samples_split=3,
        min_samples_leaf=1,
        max_features='sqrt',
        class_weight='balanced',  # Handle imbalanced classes (53 vs 160)
        random_state=42,
        n_jobs=-1
    )

    # Cross-validation
    print("\n" + "=" * 60)
    print("CROSS-VALIDATION RESULTS")
    print("=" * 60)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(rf, X_scaled, y, cv=cv, scoring='accuracy')
    print(f"5-Fold CV Accuracy: {scores.mean():.4f} (+/- {scores.std():.4f})")
    print(f"Individual folds: {[f'{s:.4f}' for s in scores]}")

    f1_scores = cross_val_score(rf, X_scaled, y, cv=cv, scoring='f1')
    print(f"5-Fold CV F1-Score: {f1_scores.mean():.4f} (+/- {f1_scores.std():.4f})")

    # Train on full dataset
    rf.fit(X_scaled, y)

    # Full dataset evaluation
    y_pred = rf.predict(X_scaled)
    print(f"\nFull Dataset Accuracy: {accuracy_score(y, y_pred):.4f}")
    print(f"\nClassification Report:")
    print(classification_report(y, y_pred, target_names=['CLEAN', 'INFESTED']))
    print(f"Confusion Matrix:")
    print(confusion_matrix(y, y_pred))

    return rf, scaler


# ---------- MAIN ----------
if __name__ == "__main__":
    print("=" * 60)
    print("WOOD BORER DETECTION - MODEL TRAINING")
    print("=" * 60)

    # Check directories
    if not CLEAN_DIR.exists():
        print(f"ERROR: Clean directory not found: {CLEAN_DIR}")
        sys.exit(1)
    if not INFESTED_DIR.exists():
        print(f"ERROR: Infested directory not found: {INFESTED_DIR}")
        sys.exit(1)

    # Load and extract features
    X, y, filenames = load_dataset()
    print(f"\nDataset loaded: {len(X)} samples ({sum(y==0)} clean, {sum(y==1)} infested)")
    print(f"Feature vector size: {X.shape[1]} features per sample")

    # Train
    model, scaler = train_model(X, y)

    # Save model + scaler
    model_data = {
        'model': model,
        'scaler': scaler,
        'feature_count': X.shape[1],
        'classes': ['CLEAN', 'INFESTED'],
        'n_mfcc': N_MFCC
    }
    with open(OUTPUT_MODEL, 'wb') as f:
        pickle.dump(model_data, f)
    print(f"\nModel saved to: {OUTPUT_MODEL}")
    print(f"Model size: {OUTPUT_MODEL.stat().st_size / 1024:.1f} KB")
    print("\nDone! You can now use this model in app.py")
