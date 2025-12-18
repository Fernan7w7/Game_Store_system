#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# Cleanup old instances just in case
pkill -f "server.developer_service" 2>/dev/null || true
pkill -f "server.lobby_service" 2>/dev/null || true
pkill -f "server.chat_service" 2>/dev/null || true

echo "Starting servers..."

# Start Developer Service & save its PID
python3 -m server.developer_service &
PID_DEV=$!

# Start Lobby Service & save its PID
python3 -m server.lobby_service &
PID_LOBBY=$!

# 4. Start Chat Service (NEW)
python3 -m server.chat_service &
PID_CHAT=$!

# Define cleanup to kill ONLY these two PIDs
cleanup() {
    echo ""
    echo "Stopping servers..."
    kill $PID_DEV $PID_LOBBY $PID_CHAT 2>/dev/null || true
}

# 5. Trap Ctrl+C (INT) and Exit signals
trap cleanup INT TERM EXIT

# 6. Wait for processes to finish
wait