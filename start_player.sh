#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# ==================== 1. AUTO-SETUP ====================
if [ ! -d "venv" ]; then
    echo "[Launcher] First time run detected. Setting up environment..."
    python3 -m venv venv
    echo "[Launcher] Setup complete!"
fi

# ==================== 2. NETWORK LOGIC ====================
if command -v hostname &> /dev/null; then
    MY_HOSTNAME=$(hostname)
else
    MY_HOSTNAME="personal-device"
fi

if [[ "$MY_HOSTNAME" == linux* ]]; then
    echo "[Launcher] Detected Lab Machine ($MY_HOSTNAME). Using Auto-Config."
else
    echo "[Launcher] Detected Personal Device. Forcing SSH Tunnel mode (127.0.0.1)."
    #export HW3_SERVER_IP="127.0.0.1"
    export HW3_SERVER_IP="140.113.17.11"
fi

# ==================== 3. EXECUTION (FIXED) ====================
# We ensure PYTHONPATH includes the current folder so imports work
export PYTHONPATH=$PYTHONPATH:$(pwd)

./venv/bin/python -m player_client.lobby_client