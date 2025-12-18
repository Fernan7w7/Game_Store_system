#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# 1. Detect if we are on a Laptop or Lab Machine
if command -v hostname &> /dev/null; then
    MY_HOSTNAME=$(hostname)
else
    MY_HOSTNAME="personal-device"
fi

if [[ "$MY_HOSTNAME" == linux* ]]; then
    # Lab Machine -> Do nothing. Config.py will use the correct LAN IP.
    # echo "[Dev Launcher] Detected Lab Machine."
    :
else
    # Personal Laptop -> Force Localhost (SSH Tunnel)
    echo "[Dev Launcher] Detected Personal Device. Forcing SSH Tunnel mode (127.0.0.1)."
    #export HW3_SERVER_IP="127.0.0.1"
    export HW3_SERVER_IP="140.113.17.11"
fi

# 2. Run the Developer Client
# (We generally don't need venv for the dev client unless you import game libs)
python3 -m developer_client.developer_client