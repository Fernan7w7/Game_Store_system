import socket
import json
import sys
import threading

try:
    from shared.config import HOST_BIND_IP
except ImportError:
    HOST_BIND_IP = "0.0.0.0"

# Usage: python3 server.py <port> <max_players>

def send_json(conn, obj):
    try:
        conn.sendall((json.dumps(obj) + "\n").encode())
    except BrokenPipeError:
        pass

def recv_json(conn):
    try:
        f = conn.makefile("r")
        line = f.readline()
        if not line:
            return None
        return json.loads(line)
    except (ConnectionResetError, json.JSONDecodeError):
        return None

def main():
    # FIX: Allow 2 OR 3 arguments. 
    # The Lobby sends 3: [server.py, port, max_players]
    if len(sys.argv) < 2:
        print("Usage: server.py <port> [max_players]")
        return

    port = int(sys.argv[1])
    
    # Optional: Read max_players if provided, otherwise default to 2
    max_players = int(sys.argv[2]) if len(sys.argv) > 2 else 2

    # Use the correct bind IP
    host = HOST_BIND_IP 

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError as e:
            print(f"[RPS SERVER] Bind failed on {host}:{port} -> {e}")
            return
            
        s.listen(max_players)
        print(f"[RPS SERVER] Listening on {host}:{port}")
        # Flush stdout so Lobby can see the log immediately
        sys.stdout.flush()

        # accept two players
        try:
            conn1, addr1 = s.accept()
            print(f"[RPS] Player 1 connected from {addr1}")
            sys.stdout.flush()
            
            conn2, addr2 = s.accept()
            print(f"[RPS] Player 2 connected from {addr2}")
            sys.stdout.flush()
        except Exception as e:
            print(f"[RPS] Accept error: {e}")
            return

        with conn1, conn2:
            send_json(conn1, {"type": "assign", "player": 1})
            send_json(conn2, {"type": "assign", "player": 2})

            rounds_to_play = 3
            send_json(conn1, {"type": "start", "rounds": rounds_to_play})
            send_json(conn2, {"type": "start", "rounds": rounds_to_play})

            score1 = 0
            score2 = 0

            def get_move(conn, player_id, round_no):
                send_json(conn, {"type": "your_move", "round": round_no})
                msg = recv_json(conn)
                if not msg or msg.get("type") != "move":
                    return None
                choice = msg.get("choice", "").upper()
                if choice not in ("R", "P", "S"):
                    return None
                return choice

            def who_wins(c1, c2):
                if c1 == c2:
                    return 0
                if (c1 == "R" and c2 == "S") or (c1 == "P" and c2 == "R") or (c1 == "S" and c2 == "P"):
                    return 1
                return 2

            for r in range(1, rounds_to_play + 1):
                c1 = get_move(conn1, 1, r)
                c2 = get_move(conn2, 2, r)
                if c1 is None or c2 is None:
                    break

                w = who_wins(c1, c2)
                if w == 1:
                    score1 += 1
                elif w == 2:
                    score2 += 1

                round_info = {
                    "type": "round_result",
                    "round": r,
                    "p1_choice": c1,
                    "p2_choice": c2,
                    "winner": w,
                    "score1": score1,
                    "score2": score2
                }
                send_json(conn1, round_info)
                send_json(conn2, round_info)

            # determine final winner
            if score1 > score2:
                final_winner = 1
            elif score2 > score1:
                final_winner = 2
            else:
                final_winner = 0

            game_over_msg = {
                "type": "game_over",
                "score1": score1,
                "score2": score2,
                "winner": final_winner
            }
            send_json(conn1, game_over_msg)
            send_json(conn2, game_over_msg)

            print("[RPS SERVER] Game finished. Closing.")

if __name__ == "__main__":
    main()