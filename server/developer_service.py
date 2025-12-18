import socket
import threading
import json
import zipfile
import io
import shutil
from pathlib import Path
from shared.config import HOST_BIND_IP, DEV_PORT
from shared.framing import recv_lp_json, send_lp_json, recv_bytes 
from shared.game_spec import validate_game_package, load_game_config

HOST = HOST_BIND_IP

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
GAME_STORAGE_DIR = BASE_DIR / "game_storage"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
# ===================== PATHS FOR STORAGE =====================
DEV_ACCOUNTS_PATH = STORAGE_DIR / "developers.json"
DEV_SESSIONS_PATH = STORAGE_DIR / "active_dev_sessions.json"
GAMES_METADATA_PATH = STORAGE_DIR / "games_metadata.json"

for p, default in [
    (DEV_ACCOUNTS_PATH, {}),
    (DEV_SESSIONS_PATH, {}),
    (GAMES_METADATA_PATH, {}),
]:
    if not p.exists():
        p.write_text(json.dumps(default), encoding="utf-8")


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
    print(f"[DEV] New connection from {addr}")
    with conn:
        while True:
            try:
                req = recv_lp_json(conn)
                if req is None:
                    break  # client closed
                
                resp = handle_request(req, conn)
                
                if resp: 
                    send_lp_json(conn, resp)
                    
            except Exception as e:
                print(f"Error handling client {addr}: {e}")
                try:
                    send_lp_json(conn, {"status": "error", "message": str(e)})
                except Exception:
                    pass
                break

def handle_request(req: dict, conn: socket.socket) -> dict:
    # TODO: implement:
    # - register_dev            DONE
    # - login_dev               DONE
    # - upload_game             DONE
    # - update_game             DONE
    # - take_down_game          DONE
    t = req.get("type")

    # ===================== DEVELOPER REGISTER =====================
    if t == "register_dev":
        username = req.get("username")
        password = req.get("password")

        devs = load_json(DEV_ACCOUNTS_PATH, {})
        if username in devs:
            return {"status": "error", "message": "username already exists"}

        devs[username] = {"password": password}
        save_json(DEV_ACCOUNTS_PATH, devs)
        return {"status": "ok"}

    # ======================= DEVELOPER LOGIN =======================
    if t == "login_dev":
        username = req.get("username")
        password = req.get("password")

        devs = load_json(DEV_ACCOUNTS_PATH, {})
        if username not in devs:
            return {"status": "error", "message": "username not found"}

        if devs[username]["password"] != password:
            return {"status": "error", "message": "wrong password"}

        sessions = load_json(DEV_SESSIONS_PATH, {})
        if username in sessions:
            # reject new login if already logged in
            return {"status": "error", "message": "account already logged in elsewhere."}

        import secrets
        session_token = secrets.token_hex(16)
        sessions[username] = session_token
        save_json(DEV_SESSIONS_PATH, sessions)

        return {"status": "ok", "session": session_token}

    # ======================= UPLOAD NEW GAME (D1) =======================
    if t == "upload_game":
        return handle_upload_game(req, conn)

    # ======================= UPDATE A GAME (D2) =======================
    if t == "update_game":
        return handle_update_game(req, conn)

    # ======================= TAKEDOWN A GAME (D3) =======================
    if t == "take_down_game":
        return handle_take_down_game(req)

    # ======================= LOGOUT) =======================
    if t == "logout_dev":
        return handle_logout_dev(req)

    if t == "list_my_games":
        return handle_list_my_games(req)

    
    # ======================= PING HELPER SERVICE  =======================
    if t == "ping":
        return handle_ping(req)

    return {"status": "error", "message": f"unknown type: {t}"}

def handle_list_my_games(req: dict) -> dict:
    session = req.get("session")
    if not session:
        return {"status": "error", "message": "missing session"}

    dev = get_dev_from_session(session)
    if not dev:
        return {"status": "error", "message": "invalid session"}

    games = load_json(GAMES_METADATA_PATH, {})
    result = []
    for name, meta in games.items():
        if meta.get("owner") != dev:
            continue
        result.append({
            "name": name,
            "active": meta.get("active", True),
            "latest_version": sorted(meta.get("versions", {}).keys())[-1] if meta.get("versions") else None,
            "description": meta.get("description", "")
        })

    result.sort(key=lambda x: x["name"])
    return {"status": "ok", "games": result}


def handle_ping(req: dict) -> dict:
    return {
        "status": "ok",
        "message": "pong from developer_service"
    }

def get_dev_from_session(session_token: str):
    sessions = load_json(DEV_SESSIONS_PATH, {})
    for uname, token in sessions.items():
        if token == session_token:
            return uname
    return None

def handle_take_down_game(req: dict) -> dict:
    session = req.get("session")
    game_name = req.get("game_name")

    if not session or not game_name:
        return {"status": "error", "message": "missing session or game_name"}

    dev_username = get_dev_from_session(session)
    if not dev_username:
        return {"status": "error", "message": "invalid session"}

    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        return {"status": "error", "message": "game not found"}

    meta = games[game_name]
    if meta.get("owner") != dev_username:
        return {"status": "error", "message": "you do not own this game"}

    if not meta.get("active", True):
        return {"status": "error", "message": "game already taken down"}

    meta["active"] = False
    games[game_name] = meta
    save_json(GAMES_METADATA_PATH, games)

    return {"status": "ok", "message": f"game '{game_name}' taken down"}


def handle_upload_game(req: dict, conn: socket.socket) -> dict:
    session = req.get("session")
    game_name = req.get("game_name")
    version = req.get("version")
    description = req.get("description", "")
    
    # 1. Validate Session
    sessions = load_json(DEV_SESSIONS_PATH, {})
    dev_username = None
    for uname, token in sessions.items():
        if token == session:
            dev_username = uname
            break
    if not dev_username:
        return {"status": "error", "message": "invalid session"}

    # 2. Prepare Destination
    dst_dir = GAME_STORAGE_DIR / game_name / version
    if dst_dir.exists():
        return {"status": "error", "message": "version already exists"}

    # 3. Tell Client "Ready"
    send_lp_json(conn, {"status": "ready_to_receive"})

    # 4. Receive Bytes
    zip_data = recv_bytes(conn)
    if not zip_data:
        return {"status": "error", "message": "upload connection failed"}

    # 5. Unzip
    try:
        dst_dir.mkdir(parents=True, exist_ok=True)
        zip_io = io.BytesIO(zip_data)
        with zipfile.ZipFile(zip_io, 'r') as zip_ref:
            zip_ref.extractall(dst_dir)
    except Exception as e:
        if dst_dir.exists(): shutil.rmtree(dst_dir)
        return {"status": "error", "message": f"unzip failed: {e}"}

    # 6. Update Metadata
    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        games[game_name] = {
            "owner": dev_username,
            "active": True,
            "description": description,
            "versions": {}
        }
    games[game_name]["versions"][version] = {"description": description}
    save_json(GAMES_METADATA_PATH, games)

    return {"status": "ok", "message": "upload complete"}

def handle_update_game(req: dict, conn: socket.socket) -> dict:
    session = req.get("session")
    game_name = req.get("game_name")
    version = req.get("version")
    description = req.get("description", "")
    # Note: We ignore 'local_path' in the request because the file comes via socket

    if not session or not game_name or not version:
        return {"status": "error", "message": "missing fields"}

    # 1. Validate Developer Session
    sessions = load_json(DEV_SESSIONS_PATH, {})
    dev_username = None
    for uname, token in sessions.items():
        if token == session:
            dev_username = uname
            break
    if dev_username is None:
        return {"status": "error", "message": "invalid session"}

    # 2. Load Metadata & Check Ownership
    games = load_json(GAMES_METADATA_PATH, {})
    if game_name not in games:
        return {"status": "error", "message": "game not found"}

    if games[game_name]["owner"] != dev_username:
        return {"status": "error", "message": "you do not own this game"}

    if version in games[game_name]["versions"]:
        return {"status": "error", "message": "version already exists"}

    # 3. Prepare Destination
    dst = GAME_STORAGE_DIR / game_name / version
    if dst.exists():
        return {"status": "error", "message": "version directory already exists on server"}

    # 4. NETWORK TRANSFER PROTOCOL
    # Tell Client "Ready"
    send_lp_json(conn, {"status": "ready_to_receive"})

    # Receive Bytes
    zip_data = recv_bytes(conn)
    if not zip_data:
        return {"status": "error", "message": "connection lost during update upload"}

    # 5. Unzip
    try:
        dst.mkdir(parents=True, exist_ok=True)
        zip_io = io.BytesIO(zip_data)
        with zipfile.ZipFile(zip_io, 'r') as zip_ref:
            zip_ref.extractall(dst)
            
    except Exception as e:
        if dst.exists(): shutil.rmtree(dst)
        return {"status": "error", "message": f"unzip failed: {e}"}

    # 6. Update Metadata
    games[game_name]["versions"][version] = {"description": description}
    save_json(GAMES_METADATA_PATH, games)

    return {"status": "ok", "message": "version updated successfully"}


def handle_logout_dev(req: dict) -> dict:
    session = req.get("session")
    if not session:
        return {"status": "error", "message": "missing session"}

    sessions = load_json(DEV_SESSIONS_PATH, {})

    # find the user by session token
    target_user = None
    for username, token in sessions.items():
        if token == session:
            target_user = username
            break

    if not target_user:
        return {"status": "error", "message": "invalid session"}

    # remove session
    del sessions[target_user]
    save_json(DEV_SESSIONS_PATH, sessions)

    return {"status": "ok", "message": "logged out"}

def main():
    print(f"[DEV] Developer service listening on port {DEV_PORT}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((HOST, DEV_PORT))
        s.listen()
        while True:
            conn, addr = s.accept()
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()

if __name__ == "__main__":
    main()