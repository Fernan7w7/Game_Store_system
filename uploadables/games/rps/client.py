import socket
import json
import sys

# Usage: python3 client.py <host> <port>

def send_json(conn, obj):
    conn.sendall((json.dumps(obj) + "\n").encode())

def recv_json_line(f):
    line = f.readline()
    if not line:
        return None
    return json.loads(line)


def main():
    if len(sys.argv) != 3:
        print("Usage: client.py <host> <port>")
        return

    host = sys.argv[1]
    port = int(sys.argv[2])

    with socket.create_connection((host, port)) as s:
        print(f"[RPS CLIENT] Connected to game server at {host}:{port}")
        f = s.makefile("r")

        player_id = None

        while True:
            msg = recv_json_line(f)
            if msg is None:
                print("[RPS CLIENT] Connection closed by server.")
                break

            t = msg.get("type")

            if t == "assign":
                player_id = msg.get("player")
                print(f"You are Player {player_id}.")

            elif t == "start":
                rounds = msg.get("rounds")
                print(f"Game start! Best of {rounds} rounds.")

            elif t == "your_move":
                r = msg.get("round")
                while True:
                    move = input(f"Round {r} - Enter your move (R/P/S): ").strip().upper()
                    if move in ("R", "P", "S"):
                        break
                    print("Invalid move, please enter R, P, or S.")
                send_json(s, {"type": "move", "choice": move})

            elif t == "round_result":
                r = msg.get("round")
                c1 = msg.get("p1_choice")
                c2 = msg.get("p2_choice")
                w = msg.get("winner")
                s1 = msg.get("score1")
                s2 = msg.get("score2")
                print(f"Round {r} result:")
                print(f"  Player 1: {c1}, Player 2: {c2}")
                if w == 0:
                    print("  -> Draw")
                else:
                    print(f"  -> Player {w} wins this round")
                print(f"Current score: P1={s1}, P2={s2}")

            elif t == "game_over":
                s1 = msg.get("score1")
                s2 = msg.get("score2")
                w = msg.get("winner")
                print("Game over!")
                print(f"Final score: P1={s1}, P2={s2}")
                if w == 0:
                    print("Result: Draw")
                else:
                    print(f"Result: Player {w} wins!")
                break


if __name__ == "__main__":
    main()
