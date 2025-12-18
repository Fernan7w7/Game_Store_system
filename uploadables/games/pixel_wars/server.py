import sys
import socket
import threading
import json
import time

# --- Game State ---
GRID_SIZE = 8
# -1 means empty. 0,1,2,3 correspond to Player IDs
GRID = [[-1 for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]
SCORES = {}
GAME_DURATION = 30  # seconds

def broadcast(clients, msg_dict):
    data = json.dumps(msg_dict).encode('utf-8')
    # Simple length-prefixed framing: 4 bytes length + json
    header = len(data).to_bytes(4, byteorder='big')
    for c in clients:
        try:
            c.sendall(header + data)
        except:
            pass

def handle_client(conn, player_id, clients):
    print(f"[SERVER] Player {player_id} handler started.")
    while True:
        try:
            # Read header
            header = conn.recv(4)
            if not header: break
            length = int.from_bytes(header, byteorder='big')
            body = conn.recv(length).decode('utf-8')
            data = json.loads(body)

            if data["type"] == "click":
                r, c = data["r"], data["c"]
                # Logic: You can paint any tile that isn't already yours
                if 0 <= r < GRID_SIZE and 0 <= c < GRID_SIZE:
                    if GRID[r][c] != player_id:
                        GRID[r][c] = player_id
                        # Broadcast update immediately
                        broadcast(clients, {
                            "type": "update", 
                            "r": r, 
                            "c": c, 
                            "owner": player_id
                        })
        except:
            break
    print(f"[SERVER] Player {player_id} disconnected.")

def main():
    # Lobby passes port and player count as arguments
    if len(sys.argv) < 3:
        print("Usage: server.py <port> <max_players>")
        sys.exit(1)

    port = int(sys.argv[1])
    max_players = int(sys.argv[2])

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', port))
    s.listen(max_players)

    print(f"[GAME] Pixel War Server listening on {port}. Waiting for {max_players} players...")

    clients = []
    
    # 1. Accept all players
    for i in range(max_players):
        conn, addr = s.accept()
        clients.append(conn)
        print(f"[GAME] Player {i} connected from {addr}")
        # Send them their ID
        msg = json.dumps({"type": "welcome", "id": i, "total": max_players, "duration": GAME_DURATION}).encode('utf-8')
        conn.sendall(len(msg).to_bytes(4, byteorder='big') + msg)
        
        # Start input thread
        t = threading.Thread(target=handle_client, args=(conn, i, clients), daemon=True)
        t.start()

    # 2. Start Game
    print("[GAME] All players connected. Starting in 3 seconds...")
    time.sleep(1) # Give clients time to init
    broadcast(clients, {"type": "start"})
    
    # 3. Game Timer
    time.sleep(GAME_DURATION)
    
    # 4. End Game
    # Calculate winner
    counts = {}
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            owner = GRID[r][c]
            if owner != -1:
                counts[owner] = counts.get(owner, 0) + 1
    
    print("[GAME] Game Over. Scores:", counts)
    broadcast(clients, {"type": "game_over", "scores": counts})
    
    time.sleep(2) # Let clients see results
    s.close()

if __name__ == "__main__":
    main()
