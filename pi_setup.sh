#!/bin/bash
# pi_setup.sh
# Usage: sudo bash pi_setup.sh /path/to/device_client.py http://<SERVER_IP>:5000 device-id plughw:3,0

set -euo pipefail
CLIENT_SRC="$1"
SERVER_URL="$2"
DEVICE_ID="${3:-pi-device}"
ARECORD_DEVICE="${4:-plughw:3,0}"

echo "Installing dependencies (requests)..."
python3 -m pip install --user requests || true

# Optionally recommend librosa for on-device MFCCs
echo "(Optional) To enable MFCC extraction on the Pi install librosa and numpy (may take time):"
echo "  python3 -m pip install --user numpy librosa soundfile"

# Copy client into /usr/local/bin
DEST_DIR=/usr/local/bin
if [ ! -f "$CLIENT_SRC" ]; then
  echo "Client source $CLIENT_SRC not found"
  exit 1
fi
sudo cp "$CLIENT_SRC" "$DEST_DIR/device_client.py"
sudo chmod +x "$DEST_DIR/device_client.py"

# Create systemd service
SERVICE_FILE=/etc/systemd/system/device-client.service
sudo bash -c "cat > $SERVICE_FILE" <<EOF
[Unit]
Description=Wood Borer Device Client
After=network.target

[Service]
Type=simple
User=$(whoami)
ExecStart=$DEST_DIR/device_client.py --server $SERVER_URL --device-id $DEVICE_ID --arecord-device $ARECORD_DEVICE --threshold 500
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable device-client.service
sudo systemctl start device-client.service

echo "Service started. Check status with: sudo systemctl status device-client.service"
