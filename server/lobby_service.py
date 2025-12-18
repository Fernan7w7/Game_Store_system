import subprocess
import itertools
import threading
import zipfile
import socket
import atexit
import signal
import json
import time
import os
import io
from shared.framing import recv_lp_json, send_lp_json, recv_bytes, send_bytes
from shared.game_spec import load_game_config, ver_key
from shared.config import HOST_BIND_IP, LOBBY_PORT
from pathlib import Path

HOST = HOST_BIND_IP

# ===================== global room storage =====================
ROOMS = {}  # room_id -> dict
ROOM_ID_COUNTER = itertools.count(1)
ROOM_PROCESSES = {}

GAME_PORT_START = 12104
GAME_PORT_END   = 12199
ACTIVE_GAME_PORTS = set()

ROOMS_LOCK = threading.Lock()
PORTS_LOCK = threading.Lock()

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
GAME_STORAGE_DIR = BASE_DIR / "game_storage"

STORAGE_DIR.mkdir(parents=True, exist_ok=True)
GAME_STORAGE_DIR.mkdir(parents=True, exist_ok=True)

# ===================== PATHS FOR STORAGE =====================
PLAYER_ACCOUNTS_PATH = STORAGE_DIR / "players.json"
PLAYER_SESSIONS_PATH = STORAGE_DIR / "active_player_sessions.json"
GAMES_METADATA_PATH = STORAGE_DIR / "games_metadata.json"
REVIEWS_PATH = STORAGE_DIR / "reviews.json"
PLAY_HISTORY_PATH = STORAGE_DIR / "play_history.json"


for p, default in [
    (PLAYER_ACCOUNTS_PATH, {}),
    (PLAYER_SESSIONS_PATH, {}),
    (GAMES_METADATA_PATH, {}),
    (REVIEWS_PATH, []),
    (PLAY_HISTORY_PATH, []),
]:
    if not p.exists():
        p.write_text(json.dumps(default), encoding="utf-8")

def monitor_game_processes():
    """
    Background thread that cleans up rooms when their game server dies.
    """
    print("[LOBBY] Game Process Monitor started.")
    while True:
        time.sleep(2)
        
        with ROOMS_LOCK:
            # We iterate a copy of keys because we might delete items
            active_rids = list(ROOM_PROCESSES.keys())
            
            for rid in active_rids:
                proc = ROOM_PROCESSES.get(rid)
                if not proc: 
                    continue
                
                # check if process is still running (None = running)
                ret_code = proc.poll()
                
                if ret_code is not None:
                    # Process is DEAD. Clean up!
                    print(f"[LOBBY] Room {rid} process ended (exit code {ret_code}). cleaning up...")
                    
                    # 1. Stop tracking process
                    del ROOM_PROCESSES[rid]
                    
                    # 2. Remove Room & Free Port
                    if rid in ROOMS:
                        room = ROOMS[rid]
                        port = room.get("game_port")
                        
                        # Free the port
                        with PORTS_LOCK:
                            if port in ACTIVE_GAME_PORTS:
                                ACTIVE_GAME_PORTS.remove(port)
                        
                        # Delete the room
                        del ROOMS[rid]
                        print(f"[LOBBY] Room {rid} deleted.")

def load_json(path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return default

def save_json(path, data):
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def handle_client(conn, addr):
    print(f"[LOBBY] New connection from {addr}")
    with conn:
        while True:
            try:
                req = recv_lp_json(conn)
                if req is None: break
                
                # CHANGE: Pass 'conn' here
                resp = handle_request(req, conn)
                
                # Only send response if the handler didn't do it already
                if resp:
                    send_lp_json(conn, resp)
            except Exception as e:
                print(f"Error: {e}")
                break

def get_latest_version_for_game(game_name: str):
    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        return None
    meta = games[game_name]
    if not meta.get("active", True):
        return None
    versions = meta.get("versions", {})
    if not versions:
        return None
        
    return max(versions.keys(), key=ver_key)

def get_player_from_session(session: str):
    sessions = load_json(PLAYER_SESSIONS_PATH, {})
    for uname, token in sessions.items():
        if token == session:
            return uname
    return None

def allocate_game_port():
    with PORTS_LOCK:
        for p in range(GAME_PORT_START, GAME_PORT_END + 1):
            if p not in ACTIVE_GAME_PORTS:
                ACTIVE_GAME_PORTS.add(p)
                return p
    return None

def handle_request(req: dict, conn: socket.socket) -> dict:
    # TODO: implement:
    # ---- requirement--------------|-finished?-|
    # - register_player             |   DONE    |
    # - login_player                |   DONE    |
    # - list_games                  |   DONE    |
    # - download_game (P2)          |   DONE    |
    # - create_room / join_room (P3)|   DONE    |
    # - submit_review (P4)          |   DONE    |

    t = req.get("type")

    # ===================== PLAYER REGISTER =====================
    if t == "register_player":
        username = req.get("username")
        password = req.get("password")

        players = load_json(PLAYER_ACCOUNTS_PATH, {})
        if username in players:
            return {"status": "error", "message": "username already exists"}

        players[username] = {"password": password}
        save_json(PLAYER_ACCOUNTS_PATH, players)
        return {"status": "ok"}

    # ===================== PLAYER LOGIN =====================
    if t == "login_player":
        username = req.get("username")
        password = req.get("password")

        players = load_json(PLAYER_ACCOUNTS_PATH, {})
        if username not in players:
            return {"status": "error", "message": "username not found"}

        if players[username]["password"] != password:
            return {"status": "error", "message": "wrong password"}

        sessions = load_json(PLAYER_SESSIONS_PATH, {})
        if username in sessions:
            return {"status": "error", "message": "account already logged in elsewhere"}

        import secrets
        session_token = secrets.token_hex(16)
        sessions[username] = session_token
        save_json(PLAYER_SESSIONS_PATH, sessions)

        return {"status": "ok", "session": session_token}

    # ===================== GAME LISTING ======================
    if t == "list_games":
        return handle_list_games(req)

    # ===================== GAME DOWNLOAD ======================
    if t == "download_game":
        return handle_download_game(req, conn)

    # ===================== ROOM OPTIONS =====================
    if t == "create_room":
        return handle_create_room(req)

    if t == "list_rooms":
        return handle_list_rooms(req)

    if t == "join_room":
        return handle_join_room(req)

    if t == "room_status":
        return handle_room_status(req)

    # ===================== REVIEW OPTIONS =====================
    if t == "submit_review":
        return handle_submit_review(req)

    if t == "list_reviews":
        return handle_list_reviews(req)

    # ===================== PLAYER LOGOUT =====================
    if t == "logout_player":
        return handle_logout_player(req)

    if t == "end_room":
        return handle_end_room(req)


    if t == "record_play":
        return handle_record_play(req)
    
    if t == "leave_room":
        return handle_leave_room(req)

    if t == "cleanup_rooms":
        return handle_cleanup_rooms(req)


    if t == "ping":
        return {"status": "ok", "message": "pong from lobby_service"}

    return {"status": "error", "message": f"unknown type: {t}"}

def handle_leave_room(req: dict) -> dict:
    session = req.get("session")
    room_id = req.get("room_id")
    if not session or room_id is None:
        return {"status": "error", "message": "missing session or room_id"}

    player = get_player_from_session(session)
    if not player:
        return {"status": "error", "message": "invalid session"}

    room = ROOMS.get(room_id)
    if not room:
        return {"status": "error", "message": "room not found"}

    if player not in room.get("players", []):
        return {"status": "error", "message": "you are not in this room"}

    # demo-safe rule: do not allow leaving a running room
    if room.get("status") == "running":
        return {"status": "error", "message": "cannot leave a running room"}

    room["players"].remove(player)

    # if host leaves, transfer host to first remaining player (or none)
    if room.get("host") == player:
        room["host"] = room["players"][0] if room["players"] else None

    # if room empty, delete it
    if not room["players"]:
        del ROOMS[room_id]
        return {"status": "ok", "message": "left room (room removed because empty)"}

    return {"status": "ok", "message": "left room", "room": room}


def handle_cleanup_rooms(req: dict) -> dict:
    # optional utility: delete finished rooms
    to_delete = [rid for rid, r in ROOMS.items() if r.get("status") == "finished"]
    for rid in to_delete:
        del ROOMS[rid]
    return {"status": "ok", "removed": len(to_delete)}


def handle_end_room(req: dict) -> dict:
    session = req.get("session")
    room_id = req.get("room_id")
    if not session or room_id is None:
        return {"status": "error", "message": "missing session or room_id"}

    player = get_player_from_session(session)
    if not player:
        return {"status": "error", "message": "invalid session"}

    room = ROOMS.get(room_id)
    if not room:
        return {"status": "error", "message": "room not found"}

    # only players in room can end it
    if player not in room.get("players", []):
        return {"status": "error", "message": "not in this room"}

    room["ended_by"] = player
    room["status"] = "finished"

    # free port
    port = room.get("game_port")
    if port in ACTIVE_GAME_PORTS:
        ACTIVE_GAME_PORTS.remove(port)

    # best-effort kill server
    pid = room.get("server_pid")
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass

    return {"status": "ok", "message": "room finished"}

def handle_record_play(req: dict) -> dict:
    session = req.get("session")
    game_name = req.get("game")

    if not session or not game_name:
        return {"status": "error", "message": "missing session or game"}

    player = get_player_from_session(session)
    if not player:
        return {"status": "error", "message": "invalid session"}

    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        return {"status": "error", "message": "game not found"}

    history = load_json(PLAY_HISTORY_PATH, [])
    for h in history:
        if h.get("player") == player and h.get("game") == game_name:
            break
    else:
        history.append({"player": player, "game": game_name})
        save_json(PLAY_HISTORY_PATH, history)

    return {"status": "ok"}


def handle_download_game(req: dict, conn: socket.socket) -> dict:
    session = req.get("session")
    game_name = req.get("game_name")

    # 1. Validation (Keep your existing checks)
    if not session or not game_name:
        return {"status": "error", "message": "missing session or game_name"}

    player_name = get_player_from_session(session)
    if not player_name:
        return {"status": "error", "message": "invalid session"}

    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        return {"status": "error", "message": "game not found"}

    meta = games[game_name]
    if not meta.get("active", True):
        return {"status": "error", "message": "game is taken down"}

    # Pick latest version
    versions = meta.get("versions", {})
    if not versions:
        return {"status": "error", "message": "no versions available"}
    latest_version = max(versions.keys(), key=ver_key)
    
    # 2. Prepare the Zip File
    src_dir = GAME_STORAGE_DIR / game_name / latest_version
    if not src_dir.exists():
         return {"status": "error", "message": "server file error: version missing"}

    print(f"[LOBBY] Zipping {game_name} v{latest_version} for {player_name}...")
    mem_zip = io.BytesIO()
    try:
        with zipfile.ZipFile(mem_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(src_dir):
                for file in files:
                    full_path = os.path.join(root, file)
                    rel = os.path.relpath(full_path, start=src_dir)
                    zf.write(full_path, arcname=rel)
    except Exception as e:
        return {"status": "error", "message": f"zip failed: {e}"}

    zip_data = mem_zip.getvalue()

    # 3. Network Transfer
    # A. Send Metadata
    response = {
        "status": "ok",
        "game_name": game_name,
        "latest_version": latest_version,
        "file_size": len(zip_data),
        "owner": meta.get("owner")
    }
    send_lp_json(conn, response)

    # B. Wait for Client to say "ready"
    client_resp = recv_lp_json(conn)
    if not client_resp or client_resp.get("status") != "ready_to_receive":
        print("Client cancelled download or error")
        return None 

    # C. Send Bytes
    print(f"[LOBBY] Sending {len(zip_data)} bytes...")
    send_bytes(conn, zip_data)

    return None


def handle_logout_player(req: dict) -> dict:
    session = req.get("session")
    if not session:
        return {"status": "error", "message": "missing session"}

    sessions = load_json(PLAYER_SESSIONS_PATH, {})

    target_user = None
    for username, token in sessions.items():
        if token == session:
            target_user = username
            break

    if not target_user:
        return {"status": "error", "message": "invalid session"}

    del sessions[target_user]
    save_json(PLAYER_SESSIONS_PATH, sessions)

    return {"status": "ok", "message": "logged out"}

def handle_list_games(req: dict) -> dict:
    """
    Return all active games with basic info:
    - owner
    - description
    - latest_version
    - avg_rating (if any)
    """
    games = load_json(GAMES_METADATA_PATH, {})
    reviews = load_json(REVIEWS_PATH, [])

    # compute average rating per game
    rating_map = {}
    for r in reviews:
        g = r.get("game")
        if not g:
            continue
        rating = r.get("rating")
        if not isinstance(rating, (int, float)):
            continue
        rating_map.setdefault(g, []).append(rating)

    avg_ratings = {
        g: (sum(vals) / len(vals)) for g, vals in rating_map.items() if vals
    }

    result_games = {}

    for name, meta in games.items():
        if not meta.get("active", True):
            continue  # game taken down

        versions = meta.get("versions", {})
        latest_version = None
        if versions:
            # pick latest by sorted key
            latest_version = max(versions.keys(), key=ver_key)


        result_games[name] = {
            "owner": meta.get("owner"),
            "description": meta.get("description", ""),
            "latest_version": latest_version,
            "avg_rating": avg_ratings.get(name)
        }

    return {"status": "ok", "games": result_games}

def handle_create_room(req: dict) -> dict:
    session = req.get("session")
    game_name = req.get("game_name")

    if not session or not game_name:
        return {"status": "error", "message": "missing session or game"}

    player = get_player_from_session(session)
    if not player:
        return {"status": "error", "message": "invalid session"}

    # =======================================================
    # CHECK METADATA FIRST (Before asking for version)
    # =======================================================
    games_meta = load_json(GAMES_METADATA_PATH, {})
    
    # 1. Does the game exist?
    if game_name not in games_meta:
        return {"status": "error", "message": "Game does not exist."}

    # 2. Is it taken down?
    # We check this NOW, before get_latest_version_for_game hides it from us
    if not games_meta[game_name].get("active", True):
        return {"status": "error", "message": "This game has been taken down by the admin."}
    # =======================================================

    # Now it is safe to ask for the version
    latest_version = get_latest_version_for_game(game_name)
    if not latest_version:
        return {"status": "error", "message": "Game files missing on server (Version Error)"}

    # Load config so room knows its capacity
    game_dir = GAME_STORAGE_DIR / game_name / latest_version
    ok, cfg_or_err = load_game_config(game_dir)
    if not ok:
        return {"status": "error", "message": f"{game_name} {latest_version}: {cfg_or_err}"}

    cfg = cfg_or_err
    if not isinstance(cfg, dict):
        return {"status": "error", "message": f"{game_name} {latest_version}: config loader returned non-dict"}

    capacity = int(cfg.get("max_players", 2))
    
    # Generate Room ID
    room_id = next(ROOM_ID_COUNTER)

    room = {
        "id": room_id,
        "game": game_name,
        "version": latest_version,
        "host": player,
        "players": [player],
        "status": "waiting",
        "max_players": capacity,
        "game_port": None,
        "server_pid": None,
        "launching": False,
    }

    with ROOMS_LOCK:
        ROOMS[room_id] = room
        room_snapshot = dict(room)

    print(f"[LOBBY] Room {room_id} created by {player} for {game_name}")
    return {"status": "ok", "room": room_snapshot}


def handle_list_rooms(req: dict) -> dict:
    rooms_list = list(ROOMS.values())
    return {"status": "ok", "rooms": rooms_list}


def handle_join_room(req: dict) -> dict:
    session = req.get("session")
    room_id = req.get("room_id")

    if not session or room_id is None:
        return {"status": "error", "message": "missing session or room_id"}

    player = get_player_from_session(session)
    if not player:
        return {"status": "error", "message": "invalid session"}

    need_launch = False

    # ---- atomic join + decide whether to launch ----
    with ROOMS_LOCK:
        room = ROOMS.get(room_id)
        if not room:
            return {"status": "error", "message": "room not found"}

        if room.get("status") != "waiting":
            return {"status": "error", "message": "room is not joinable"}

        if player in room.get("players", []):
            return {"status": "ok", "room": dict(room)}

        if len(room.get("players", [])) >= int(room.get("max_players", 2)):
            return {"status": "error", "message": "room is full"}

        room["players"].append(player)

        # Launch exactly once when capacity reached
        if (
            len(room["players"]) == int(room["max_players"])
            and room.get("status") == "waiting"
            and not room.get("launching", False)
            and room.get("server_pid") is None
        ):
            room["launching"] = True
            need_launch = True

        room_snapshot = dict(room)

    # If not full yet, return immediately
    if not need_launch:
        return {"status": "ok", "room": room_snapshot}

    # ---- launch game server outside lock ----
    port = allocate_game_port()
    if port is None:
        with ROOMS_LOCK:
            room = ROOMS.get(room_id)
            if room:
                room["launching"] = False
        return {"status": "error", "message": "no available game ports"}

    try:
        game_name = room_snapshot["game"]
        version = room_snapshot["version"]

        game_dir = GAME_STORAGE_DIR / game_name / version
        ok, cfg_or_err = load_game_config(game_dir)
        if not ok:
            raise RuntimeError(f"{game_name} {version}: {cfg_or_err}")
        cfg = cfg_or_err

        entry = (cfg.get("entry") or {})
        server_entry = entry.get("server", "server.py")  # fallback for older games

        server_script = game_dir / server_entry
        if not server_script.exists():
            raise RuntimeError(f"{game_name} {version}: server entry not found: {server_entry}")

        cmd = ["python3", server_entry, str(port), str(room_snapshot["max_players"])]

        # --- FIX: Set PYTHONPATH so game server can find 'shared' ---
        env = os.environ.copy()
        project_root = BASE_DIR.parent
        # Add project root to PYTHONPATH so imports like "from shared..." work
        env["PYTHONPATH"] = str(project_root) + ":" + env.get("PYTHONPATH", "")

        # Pass 'env' to the subprocess
        proc = subprocess.Popen(cmd, cwd=game_dir, env=env)
        # ------------------------------------------------------------

        # ---- commit launch result ----
        with ROOMS_LOCK:
            room = ROOMS.get(room_id)
            if not room:
                # room deleted while launching; cleanup
                try:
                    proc.terminate()
                except Exception:
                    pass
                raise RuntimeError("room disappeared during launch")

            room["game_port"] = port
            room["status"] = "running"
            room["server_pid"] = proc.pid
            room["launching"] = False
            ROOM_PROCESSES["launching"] = proc
            room_snapshot = dict(room)

        return {"status": "ok", "room": room_snapshot}

    except Exception as e:
        # rollback: free port
        with PORTS_LOCK:
            ACTIVE_GAME_PORTS.discard(port)

        # rollback: clear launching flag
        with ROOMS_LOCK:
            room = ROOMS.get(room_id)
            if room:
                room["launching"] = False

        return {"status": "error", "message": f"failed to start game server: {e}"}

def handle_room_status(req: dict) -> dict:
    room_id = req.get("room_id")
    if room_id is None:
        return {"status": "error", "message": "missing room_id"}
    room = ROOMS.get(room_id)
    if not room:
        return {"status": "error", "message": "room not found"}
    return {"status": "ok", "room": room}

def handle_submit_review(req: dict) -> dict:
    session = req.get("session")
    game_name = req.get("game")
    rating = req.get("rating")
    comment = req.get("comment", "")

    if not session or not game_name or rating is None:
        return {"status": "error", "message": "missing session, game, or rating"}

    player = get_player_from_session(session)
    if not player:
        return {"status": "error", "message": "invalid session"}

    # validate rating
    try:
        rating_val = float(rating)
    except (TypeError, ValueError):
        return {"status": "error", "message": "rating must be a number"}

    if not (1.0 <= rating_val <= 5.0):
        return {"status": "error", "message": "rating must be between 1 and 5"}

    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        return {"status": "error", "message": "game not found"}

    if not games[game_name].get("active", True):
        return {"status": "error", "message": "game is taken down"}

    # check play history: only allow review if player has played the game
    history = load_json(PLAY_HISTORY_PATH, [])
    has_played = any(
        (h.get("player") == player and h.get("game") == game_name)
        for h in history
    )
    if not has_played:
        return {"status": "error", "message": "you can review this game only after playing it"}

    # append review
    reviews = load_json(REVIEWS_PATH, [])
    reviews.append({
        "game": game_name,
        "player": player,
        "rating": rating_val,
        "comment": comment
    })
    save_json(REVIEWS_PATH, reviews)

    return {"status": "ok", "message": "review submitted"}

def handle_list_reviews(req: dict) -> dict:
    game_name = req.get("game")
    if not game_name:
        return {"status": "error", "message": "missing game name"}

    reviews = load_json(REVIEWS_PATH, [])
    filtered = [r for r in reviews if r.get("game") == game_name]

    return {"status": "ok", "game": game_name, "reviews": filtered}

def cleanup_subprocesses():
    print("\n[LOBBY] Shutting down... cleaning up game servers.")
    with ROOMS_LOCK:
        for rid, room in ROOMS.items():
            pid = room.get("server_pid")
            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                    print(f" - Killed game room {rid} (PID {pid})")
                except ProcessLookupError:
                    pass

def main():
    atexit.register(cleanup_subprocesses)

    # --- NEW: Start the Garbage Collector ---
    monitor_thread = threading.Thread(target=monitor_game_processes, daemon=True)
    monitor_thread.start()

    print(f"[LOBBY] Lobby service listening on port {LOBBY_PORT}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((HOST, LOBBY_PORT))
        s.listen()
        while True:
            conn, addr = s.accept()
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()

if __name__ == "__main__":
    main()
