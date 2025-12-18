import socket
import json
from pathlib import Path
import shutil
import os
import io
import zipfile
import sys
import subprocess
import importlib.util
from shared.config import HOST_PUBLIC_IP, LOBBY_PORT
from shared.framing import send_lp_json, recv_lp_json, send_bytes, recv_bytes

CURRENT_LOBBY_HOST = HOST_PUBLIC_IP
CURRENT_CURRENT_LOBBY_HOST = HOST_PUBLIC_IP

BASE_DIR = Path(__file__).resolve().parent      # .../player_client
PROJECT_ROOT = BASE_DIR.parent                  # .../HW3
DOWNLOADS_ROOT = BASE_DIR / "downloads"

def run_plugin(username, plugin_name, version="1.0.0"):
    # 1. Locate the file
    plugin_path = DOWNLOADS_ROOT / username / plugin_name / version / "plugin.py"
    
    if not plugin_path.exists():
        banner("Plugin Missing", ok=False, message=f"Please download '{plugin_name}' from the store first!")
        pause()
        return

    # 2. Load it Dynamically
    try:
        spec = importlib.util.spec_from_file_location("dynamic_plugin", plugin_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        
        # 3. Execute
        if hasattr(module, "run"):
            module.run()
        else:
            print("Error: Plugin has no 'run()' entry point.")
            pause()
    except Exception as e:
        print(f"Plugin Crash: {e}")
        pause()

def scan_installed_plugins(username):
    """
    Scans the user's download folder for ANY game that contains 'plugin.py'.
    Returns a list of dicts: [{'name': 'Global Chat', 'version': '1.0.0'}, ...]
    """
    user_root = DOWNLOADS_ROOT / username
    if not user_root.exists():
        return []

    found_plugins = []

    # 1. Loop through every folder in downloads (e.g., "Global Chat", "Super RPS")
    for game_dir in user_root.iterdir():
        if not game_dir.is_dir():
            continue
            
        # 2. Check versions inside for 'plugin.py'
        # We pick the highest version that has a plugin.py
        valid_versions = []
        for ver_dir in game_dir.iterdir():
            if ver_dir.is_dir() and (ver_dir / "plugin.py").exists():
                valid_versions.append(ver_dir.name)
        
        if valid_versions:
            # Sort to get latest version
            latest = sorted(valid_versions)[-1]
            found_plugins.append({
                "name": game_dir.name, 
                "version": latest
            })
            
    return found_plugins

def is_plugin_installed(username, plugin_name="global_chat"):
    plugin_root = DOWNLOADS_ROOT / username / plugin_name
    if not plugin_root.exists():
        return False
    
    # Check if ANY version folder contains plugin.py
    for version_dir in plugin_root.iterdir():
        if version_dir.is_dir() and (version_dir / "plugin.py").exists():
            return True
            
    return False

def get_safe_python():
    """
    Forcefully finds the venv python binary if it exists.
    Otherwise falls back to whatever is running this script.
    """
    # Check for venv/bin/python relative to PROJECT_ROOT
    venv_python = PROJECT_ROOT / "venv" / "bin" / "python"
    
    if venv_python.exists():
        return str(venv_python)
    
    # Fallback: If venv doesn't exist, hope the system python works
    return sys.executable

# ============================= UI HELPERS =============================
def clear_screen():
    os.system("clear" if os.name != "nt" else "cls")

def pause(msg="Press Enter to continue..."):
    try:
        input(msg)
    except EOFError:
        pass

def banner(title, ok=None, message=""):
    """
    ok: True/False/None
    """
    print("=" * 60)
    if ok is True:
        print(f"[SUCCESS] {title}")
    elif ok is False:
        print(f"[FAILED ] {title}")
    else:
        print(f"{title}")
    if message:
        print("-" * 60)
        print(message)
    print("=" * 60)

def ask_choice(prompt, valid):
    """
    valid = set/list of allowed strings like {"1","2","3"}
    """
    while True:
        c = input(prompt).strip()
        if c in valid:
            return c
        print("Invalid choice.")
        pause()

def send_request(obj):
    try:
        with socket.create_connection((CURRENT_LOBBY_HOST, LOBBY_PORT)) as s:
            send_lp_json(s, obj)
            resp = recv_lp_json(s)
            if resp is None:
                return {"status": "error", "message": "empty response from server"}
            return resp
    except ConnectionRefusedError:
        return {"status": "error", "message": "cannot connect to lobby server"}
    except Exception as e:
        return {"status": "error", "message": f"exception: {e}"}

def download_game_interactive(session, username, game_name):
    """
    Reusable function to handle the download flow with UI prompts.
    Returns True if download was successful or already up-to-date.
    """
    try:
        with socket.create_connection((CURRENT_LOBBY_HOST, LOBBY_PORT)) as s:
            # A. Send Request
            req = {"type": "download_game", "session": session, "game_name": game_name}
            send_lp_json(s, req)
            
            # B. Receive Metadata
            resp = recv_lp_json(s)
            if resp.get("status") != "ok":
                banner("Download failed", ok=False, message=resp.get("message"))
                return False
            
            latest_version = resp.get("latest_version")
            file_size = resp.get("file_size")
            
            local_game_root = DOWNLOADS_ROOT / username / game_name
            local_ver_dir = local_game_root / latest_version
            
            should_download = True

            # Case 1: Version already exists
            if local_ver_dir.exists():
                print(f"\n[INFO] You already have {game_name} v{latest_version} installed.")
                return True
            
            # Case 2: Update needed
            elif local_game_root.exists() and any(local_game_root.iterdir()):
                print(f"\n[UPDATE] New version v{latest_version} found! (You have an old version)")
                
            # Case 3: Fresh Install
            else:
                print(f"\n[INSTALL] Installing {game_name} v{latest_version}...")

            print(f"Downloading {file_size} bytes...")

            # C. Send "Ready" signal
            send_lp_json(s, {"status": "ready_to_receive"})

            # D. Receive Bytes
            zip_data = recv_bytes(s)
            if not zip_data:
                banner("Download failed", ok=False, message="Connection lost")
                return False
            
            # E. Save and Unzip
            # Clean up destination if it existed
            if local_ver_dir.exists():
                shutil.rmtree(local_ver_dir)
                
            local_ver_dir.mkdir(parents=True, exist_ok=True)

            zip_io = io.BytesIO(zip_data)
            with zipfile.ZipFile(zip_io, 'r') as zf:
                zf.extractall(local_ver_dir)
            
            print(f"[SUCCESS] {game_name} v{latest_version} installed.")
            return True
            
    except Exception as e:
        banner("Download Error", ok=False, message=str(e))
        return False

def pick_room(title="Select a room", allow_status=None, game_filter=None):
    """
    allow_status: None = allow all
                  set/list like {"waiting"} or {"running"}
    """
    resp = send_request({"type": "list_rooms"})
    if resp.get("status") != "ok":
        banner("Cannot list rooms", ok=False, message=resp.get("message",""))
        pause()
        return None

    rooms = resp.get("rooms", [])
    if allow_status is not None:
        allow_status = set(allow_status)
        rooms = [r for r in rooms if r.get("status") in allow_status]
    if game_filter is not None:
        rooms = [r for r in rooms if r.get("game") == game_filter]

    if not rooms:
        banner("No rooms available", ok=False)
        pause()
        return None

    clear_screen()
    print(f"=== {title} ===\n")
    for i, r in enumerate(rooms, start=1):
        rid = r.get("id")
        game = r.get("game")
        ver = r.get("version")
        status = r.get("status")
        players = r.get("players", [])
        mx = r.get("max_players")
        print(f"{i}. Room {rid} | {game} v{ver} | {status} | {len(players)}/{mx}")
    print("\n0. Cancel")

    while True:
        c = input("Choose a number: ").strip()
        if c == "0":
            return None
        if c.isdigit():
            idx = int(c)
            if 1 <= idx <= len(rooms):
                return rooms[idx-1]["id"]
        print("Invalid choice.")
        pause()


def pick_store_game(title="Select a game"):
    resp = send_request({"type": "list_games"})
    if resp.get("status") != "ok":
        banner("Cannot load store", ok=False, message=resp.get("message",""))
        pause()
        return None

    games_dict = resp.get("games", {})
    if not games_dict:
        banner("Store is empty", ok=False)
        pause()
        return None

    items = list(games_dict.items())  # [(name, info), ...]
    clear_screen()
    print(f"=== {title} ===\n")
    for i, (name, info) in enumerate(items, start=1):
        latest = info.get("latest_version")
        owner = info.get("owner")
        avg = info.get("avg_rating")
        avg_str = f"{avg:.2f}" if isinstance(avg, (int, float)) else "N/A"
        desc = info.get("description","")
        print(f"{i}. {name}  (latest={latest}, author={owner}, avg={avg_str})")
        if desc:
            print(f"   {desc}")
    print("\n0. Cancel")

    while True:
        c = input("Choose a number: ").strip()
        if c == "0":
            return None
        if c.isdigit():
            idx = int(c)
            if 1 <= idx <= len(items):
                return items[idx-1][0]
        print("Invalid choice.")
        pause()

# =============================================== ROOMS =====================================================

def list_rooms():
    resp = send_request({"type": "list_rooms"})
    if resp.get("status") != "ok":
        print("Error:", resp.get("message"))
        return []

    rooms = resp.get("rooms", [])
    if not rooms:
        print("No rooms available.")
        return []

    print("=== Rooms ===")
    for r in rooms:
        rid = r.get("id")
        game = r.get("game")
        ver = r.get("version")
        players = r.get("players", [])
        status = r.get("status")
        host = r.get("host")
        port = r.get("game_port")
        print(f"Room {rid}: game={game} v{ver}, host={host}, players={players}, status={status}, port={port}")

    return rooms

def wait_for_game_start(username, session, room_id):
    """
    Blocks the user in a 'Waiting' screen until the server sets the room status to 'running'.
    """
    import sys
    import time

    print(f"\n[LOBBY] Entered Waiting Room {room_id}...")
    print("Waiting for players to join... (Press Ctrl+C to cancel/leave)")

    try:
        while True:
            # 1. Poll the Server
            resp = send_request({"type": "room_status", "room_id": room_id})
            
            # Handle server errors (room deleted, server crash)
            if resp.get("status") != "ok":
                print(f"\n[!] Error: {resp.get('message')}")
                return

            room = resp.get("room", {})
            status = room.get("status")
            players = room.get("players", [])
            
            # UI Update
            current = len(players)
            maximum = room.get("max_players")
            sys.stdout.write(f"\r >> Status: {status.upper()} | Players: {current}/{maximum}   ")
            sys.stdout.flush()

            if status == "running":
                print(f"\n\n[GO] Room is full! Launching game...")
                time.sleep(1.0) 
                _start_game_client_for_room_id(username, session, room_id)
                break
            
            if username not in players:
                print("\n[!] You were removed from this room.")
                return

            time.sleep(1.0)

    except KeyboardInterrupt:
        # --- NEW: LEAVE ROOM ON CANCEL ---
        print("\n[LOBBY] Cancelled. Leaving room...")
        send_request({"type": "leave_room", "session": session, "room_id": room_id})
        return

def create_room(username, session):
    if not session or not username:
        banner("Not logged in", ok=False, message="Login first.")
        pause()
        return

    game_name = pick_store_game("Create room for which game?")
    if not game_name:
        banner("Cancelled")
        pause()
        return

    # 1. Ask Server to Create Room
    resp = send_request({
        "type": "create_room",
        "session": session,
        "game_name": game_name
    })

    if resp.get("status") != "ok":
        banner("Create room failed", ok=False, message=resp.get("message"))
        pause()
        return

    # 2. Check Version Consistency Immediately
    room = resp.get("room")
    server_version = room.get("version")
    
    # --- LOGIC MOVED: Check files FIRST, Wait SECOND ---
    if not is_game_downloaded(username, game_name, server_version):
        clear_screen()
        banner("Version Mismatch detected!")
        print(f"Room created for {game_name} v{server_version}.")
        print(f"You do not have this version installed.")
        
        ans = ask_choice("Download latest version now? (y/n): ", {"y", "n"})
        if ans == "y":
            success = download_game_interactive(session, username, game_name)
            if success:
                banner("Room Ready", ok=True, message=f"Room {room['id']} created and game updated.")
            else:
                banner("Download failed", ok=False, message="You might crash when starting the game.")
        else:
            banner("Warning", ok=False, message="You will likely crash when starting the game.")
    else:
        banner("Create room", ok=True, message=f"Room {room['id']} created.")

    wait_for_game_start(username, session, room['id'])



def join_room(username, session):
    if not session or not username:
        banner("Not logged in", ok=False, message="Login first.")
        pause()
        return

    room_id = pick_room("Join which room?", allow_status={"waiting"})
    if not room_id:
        banner("Cancelled")
        pause()
        return

    resp = send_request({
        "type": "join_room",
        "session": session,
        "room_id": room_id
    })

    if resp.get("status") == "ok":
        wait_for_game_start(username, session, room_id)
    else:
        banner("Join room", ok=False, message=resp.get("message", ""))
        pause()


def leave_room(username, session):
    if not session:
        banner("Not logged in", ok=False)
        pause()
        return

    rooms, err = get_rooms()
    if rooms is None:
        banner("Cannot list rooms", ok=False, message=err)
        pause()
        return

    my_rooms = [r for r in rooms if username in r.get("players", [])]
    if not my_rooms:
        banner("Leave room", ok=False, message="You are not in any rooms.")
        pause()
        return

    clear_screen()
    banner("Leave which room?")
    for i, r in enumerate(my_rooms, start=1):
        print(f"{i}. Room {r.get('id')} | {r.get('game')} v{r.get('version')} | {r.get('status')}")
    print("\n0. Cancel")

    c = input("Choose: ").strip()
    if c == "0":
        return
    if not c.isdigit() or not (1 <= int(c) <= len(my_rooms)):
        print("Invalid choice.")
        pause()
        return

    rid = my_rooms[int(c) - 1]["id"]
    resp = send_request({"type": "leave_room", "session": session, "room_id": rid})
    banner("Leave room", ok=(resp.get("status") == "ok"), message=resp.get("message", str(resp)))
    pause()

def ensure_connection():
    """
    Tries to connect to the server on startup.
    If it fails, prompts the user to enter a new IP.
    """
    global CURRENT_CURRENT_LOBBY_HOST
    
    print(f"Connecting to Lobby Server at {CURRENT_CURRENT_LOBBY_HOST}:{LOBBY_PORT}...")
    
    try:
        # Try a quick ping-like connection
        with socket.create_connection((CURRENT_CURRENT_LOBBY_HOST, LOBBY_PORT), timeout=3):
            print(f"[SUCCESS] Connected to {CURRENT_CURRENT_LOBBY_HOST}")
            return
    except (socket.timeout, ConnectionRefusedError, OSError):
        print(f"\n[!] Could not connect to {CURRENT_CURRENT_LOBBY_HOST}")
        print("    If the server is on a different machine, enter its IP below.")
        print("    (Press Enter to retry 127.0.0.1)")
        
        new_ip = input("Server IP: ").strip()
        if new_ip:
            CURRENT_CURRENT_LOBBY_HOST = new_ip
        else:
            CURRENT_CURRENT_LOBBY_HOST = "127.0.0.1"
            
        # Recursive retry (or just loop)
        ensure_connection()

# =============================================== GAME CLIENT LAUNCH =======================================
def page_register():
    clear_screen()
    banner("Register player")
    u = input("Username: ").strip()
    p = input("Password: ").strip()
    resp = send_request({"type": "register_player", "username": u, "password": p})
    banner("Register result", ok=(resp.get("status") == "ok"), message=resp.get("message", str(resp)))
    pause()

def page_login():
    clear_screen()
    banner("Login player")
    u = input("Username: ").strip()
    p = input("Password: ").strip()
    resp = send_request({"type": "login_player", "username": u, "password": p})
    ok = (resp.get("status") == "ok")
    banner("Login result", ok=ok, message=resp.get("message", str(resp)))
    pause()
    if ok:
        return u, resp.get("session")
    return None, None

def page_ping():
    clear_screen()
    banner("Ping lobby")
    resp = send_request({"type": "ping"})
    banner("Ping result", ok=(resp.get("status") == "ok"), message=resp.get("message", str(resp)))
    pause()


def is_game_downloaded(username: str, game_name: str, version: str) -> bool:
    if not username:
        return False
    local_dir = DOWNLOADS_ROOT / username / game_name / version
    return (local_dir / "client.py").exists()

def list_downloaded_games(username: str):
    """
    Returns list of tuples: (game_name, versions(list))
    ONLY includes games that have 'client.py'.
    """
    root = DOWNLOADS_ROOT / username
    if not root.exists():
        return []
    games = []
    for g in sorted(root.iterdir()):
        if not g.is_dir():
            continue
            
        valid_versions = []
        for v in g.iterdir():
            if v.is_dir() and (v / "client.py").exists():
                valid_versions.append(v.name)
        
        if valid_versions:
            games.append((g.name, sorted(valid_versions)))
            
    return games
    return games

def store_game_actions_page(username, session, game_name):
    while True:
        clear_screen()
        banner(f"Store: {game_name}")
        print("1. Download / Update")
        print("2. Submit review")
        print("3. View reviews")
        print("0. Back")
        c = ask_choice("Choose: ", {"1","2","3","0"})

        if c == "0":
            return
        elif c == "1":
            # 1. Connect and Request Download Metadata
            download_game_interactive(session, username, game_name)            
            pause()

        elif c == "2":
            clear_screen()
            banner(f"Submit review: {game_name}")
            rating_str = input("Rating (1-5): ").strip()
            try:
                rating = float(rating_str)
            except ValueError:
                banner("Invalid rating", ok=False)
                pause()
                continue
            comment = input("Comment (optional): ").strip()
            resp = send_request({"type":"submit_review","session":session,"game":game_name,"rating":rating,"comment":comment})
            banner("Submit review", ok=(resp.get("status")=="ok"), message=resp.get("message", str(resp)))
            pause()

        elif c == "3":
            view_reviews_for_game(game_name)

def pick_downloaded_game(username: str, title="Select a downloaded game"):
    games = list_downloaded_games(username)
    if not games:
        banner("No downloaded games", ok=False, message="Download a game from the store first.")
        pause()
        return None

    clear_screen()
    print(f"=== {title} ===\n")
    for i, (gname, versions) in enumerate(games, start=1):
        print(f"{i}. {gname}  (versions: {', '.join(versions)})")
    print("\n0. Back")

    while True:
        c = input("Choose: ").strip()
        if c == "0":
            return None
        if c.isdigit():
            idx = int(c)
            if 1 <= idx <= len(games):
                return games[idx - 1][0]
        print("Invalid choice.")
        pause()

def get_store_games():
    resp = send_request({"type": "list_games"})
    if resp.get("status") != "ok":
        return None, resp.get("message", "unknown error")
    return resp.get("games", {}), ""

def get_rooms():
    resp = send_request({"type": "list_rooms"})
    if resp.get("status") != "ok":
        return None, resp.get("message", "unknown error")
    return resp.get("rooms", []), ""

def rooms_for_game(rooms, game_name):
    return [r for r in rooms if r.get("game") == game_name]

def browse_store_page(username, session):
    while True:
        clear_screen()
        games, err = get_store_games()
        if games is None:
            banner("Store error", ok=False, message=err)
            pause()
            return

        if not games:
            banner("Store is empty", ok=False)
            pause()
            return

        items = list(games.items())
        print("=== Store ===\n")
        for i, (name, info) in enumerate(items, start=1):
            latest = info.get("latest_version")
            owner = info.get("owner")
            avg = info.get("avg_rating")
            avg_str = f"{avg:.2f}" if isinstance(avg, (int, float)) else "N/A"
            print(f"{i}. {name}  | latest={latest} | author={owner} | avg={avg_str}")
            desc = info.get("description", "")
            if desc:
                print(f"   {desc}")
        print("\n0. Back")

        c = input("Select a game: ").strip()
        if c == "0":
            return
        if not c.isdigit() or not (1 <= int(c) <= len(items)):
            print("Invalid choice.")
            pause()
            continue

        game_name, info = items[int(c) - 1]
        store_game_actions_page(username, session, game_name)

def view_reviews_for_game(game_name):
    clear_screen()
    resp = send_request({"type": "list_reviews", "game": game_name})
    if resp.get("status") != "ok":
        banner("View reviews failed", ok=False, message=resp.get("message", ""))
        pause()
        return

    reviews = resp.get("reviews", [])
    banner(f"Reviews: {game_name}", ok=True if reviews else None)
    if not reviews:
        print("No reviews yet.")
        pause()
        return

    for i, r in enumerate(reviews, start=1):
        print(f"{i}. {r.get('player')} - {r.get('rating')}/5")
        comment = r.get("comment", "")
        if comment:
            print(f"   {comment}")
    pause()

def _start_game_client_for_room_id(username, session, room_id: int):
    # 1. Get Room Status
    resp = send_request({"type": "room_status", "room_id": room_id})
    if resp.get("status") != "ok":
        banner("Room status failed", ok=False, message=resp.get("message", ""))
        pause()
        return

    room = resp.get("room")
    if room.get("status") != "running" or not room.get("game_port"):
        banner("Room not running", ok=False, message="Room is not running yet.")
        pause()
        return

    game_name = room["game"]
    version = room["version"]
    port = room["game_port"]

    local_game_dir = DOWNLOADS_ROOT / username / game_name / version
    client_script = local_game_dir / "client.py"

    # 2. STRICT CHECK & AUTO-FIX
    if not client_script.exists():
        clear_screen()
        banner("Missing Game Files", ok=False)
        print(f"Required: {game_name} v{version}")
        print(f"Status: Not found on your computer.")
        print("-" * 60)
        
        ans = ask_choice("Download this version now? (y/n): ", {"y", "n"})
        if ans == "y":
            success = download_game_interactive(session, username, game_name)
            if not success:
                print("Aborting launch due to download failure.")
                pause()
                return
            # Re-check existence just to be safe
            if not client_script.exists():
                print("Error: Download finished but client.py is still missing.")
                pause()
                return
        else:
            print("Aborting launch.")
            pause()
            return

    # 3. Launch
    send_request({"type": "record_play", "session": session, "game": game_name})

    clear_screen()
    banner(f"Launching {game_name} v{version} (room {room_id})", ok=None,
           message=f"Connecting to {CURRENT_LOBBY_HOST}:{port}")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT_ROOT) + (":" + env["PYTHONPATH"] if "PYTHONPATH" in env else "")

    try:
        python_bin = get_safe_python()

        r = subprocess.run([python_bin, "client.py", CURRENT_LOBBY_HOST, str(port)], cwd=local_game_dir, env=env)
        if r.returncode == 0:
            send_request({"type": "end_room", "session": session, "room_id": room_id})
            banner("Game finished", ok=True, message="Returning to menu.")
        else:
            banner("Game crashed", ok=False, message=f"client exited with code {r.returncode}")

    except Exception as e:
        banner("Launch Error", ok=False, message=str(e))
    
    finally:
        print(f"[LOBBY] Cleaning up... Leaving room {room_id}.")
        send_request({"type": "leave_room", "session": session, "room_id": room_id})
        
    pause()


# ============================================== WELCOME PAGE ===============================================
def welcome_page():
    clear_screen()
    print("=== Welcome to Game Lobby ===")
    print("1. Login")
    print("2. Register")
    print("3. Ping server")
    print("4. Exit")
    return ask_choice("Choose: ", {"1", "2", "3", "4"})

# ============================================= LOGGED IN PAGE ==============================================
def home_page(username):
    clear_screen()
    print("=== Player Home ===")
    print(f"Logged in as: {username}")
    
    # 1. Standard Options
    menu_options = [
        ("Browse store", "STORE"),
        ("Play games", "PLAY"),
        ("Active rooms", "ROOMS"),
        ("Best scored games", "SCORES"),
        ("Leave Room", "LEAVE"),
    ]

    # 2. DYNAMICALLY Add Plugins
    # We use a special prefix "PLUGIN:" to recognize these later
    my_plugins = scan_installed_plugins(username)
    for p in my_plugins:
        label = f"Run {p['name']} (Plugin)"
        # Store the data we need to run it in the key: "PLUGIN:Name:Version"
        key = f"PLUGIN:{p['name']}:{p['version']}"
        menu_options.append((label, key))

    # 3. Logout
    menu_options.append(("Logout", "LOGOUT"))

    # 4. Print & Get Choice
    valid_inputs = set()
    for i, (label, key) in enumerate(menu_options, start=1):
        print(f"{i}. {label}")
        valid_inputs.add(str(i))

    prompt_text = f"Choose (1-{len(menu_options)}): "
    c = ask_choice(prompt_text, valid_inputs)
    
    idx = int(c) - 1
    return menu_options[idx][1]

# ============================================= PLAY GAME PAGE ==============================================
def play_games_page(username, session):
    while True:
        game_name = pick_downloaded_game(username, "Play games: choose downloaded game")
        if not game_name:
            return
        play_game_rooms_page(username, session, game_name)


# ========================================= PLAY GAME - ROOMS PAGE ==========================================
def play_game_rooms_page(username, session, game_name):
    while True:
        clear_screen()
        banner(f"Play: {game_name}")
        print("1. List rooms for this game")
        print("2. Join a waiting room")
        print("3. Create a new room")
        print("4. Start game client (rooms I'm in & running)")
        print("0. Back")
        c = ask_choice("Choose: ", {"1", "2", "3", "4", "0"})
        if c == "0":
            return

        rooms, err = get_rooms()
        if rooms is None:
            banner("Room error", ok=False, message=err)
            pause()
            continue

        g_rooms = rooms_for_game(rooms, game_name)

        if c == "1":
            clear_screen()
            banner(f"Rooms for {game_name}")
            if not g_rooms:
                print("No rooms for this game.")
            else:
                for r in g_rooms:
                    rid = r.get("id")
                    status = r.get("status")
                    ver = r.get("version")
                    players = r.get("players", [])
                    mx = r.get("max_players")
                    print(f"Room {rid} | v{ver} | {status} | {len(players)}/{mx} | players={players}")
            pause()

        elif c == "2":
            # === FIX FOR JOINING ===
            rid = pick_room(f"Join {game_name} room", allow_status={"waiting"}, game_filter=game_name)
            if not rid:
                continue
            resp = send_request({"type": "join_room", "session": session, "room_id": rid})
            
            if resp.get("status") == "ok":
                # START WAITING IMMEDIATELY
                wait_for_game_start(username, session, rid)
            else:
                banner("Join room", ok=False, message=resp.get("message", str(resp)))
                pause()

        elif c == "3":
            # === FIX FOR CREATING ===
            resp = send_request({"type": "create_room", "session": session, "game_name": game_name})
            
            if resp.get("status") == "ok":
                room_id = resp["room"]["id"]
                # START WAITING IMMEDIATELY
                wait_for_game_start(username, session, room_id)
            
            # ================= ADD THIS BLOCK =================
            else:
                banner("Create room failed", ok=False, message=resp.get("message", "Unknown error"))
                pause()
            # ==================================================

        elif c == "4":
            # start game only for running rooms this user is in
            my_running = [r for r in g_rooms if r.get("status") == "running" and username in r.get("players", [])]
            if not my_running:
                banner("No running rooms", ok=False, message="You are not in any running room for this game.")
                pause()
                continue

            # pick from my_running
            clear_screen()
            print(f"=== Running rooms for {game_name} (you are in) ===\n")
            for i, r in enumerate(my_running, start=1):
                print(f"{i}. Room {r.get('id')} | port {r.get('game_port')}")
            print("\n0. Back")
            ch = input("Choose: ").strip()
            if ch == "0":
                continue
            if not ch.isdigit() or not (1 <= int(ch) <= len(my_running)):
                print("Invalid choice.")
                pause()
                continue
            room_id = my_running[int(ch) - 1]["id"]

            _start_game_client_for_room_id(username, session, room_id)


# =============================================== ACTIVE ROOM MENU =================================================
def active_rooms_page(username, session):
    while True:
        rooms, err = get_rooms()
        if rooms is None:
            banner("Cannot list rooms", ok=False, message=err)
            pause()
            return

        active = [r for r in rooms if r.get("status") in ("waiting", "running")]
        clear_screen()
        banner("Active rooms")
        if not active:
            print("No active rooms.")
            pause()
            return

        for i, r in enumerate(active, start=1):
            print(f"{i}. Room {r.get('id')} | {r.get('game')} v{r.get('version')} | {r.get('status')} | "
                  f"{len(r.get('players', []))}/{r.get('max_players')}")

        print("\n0. Back")
        c = input("Select a room: ").strip()
        if c == "0":
            return
        if not c.isdigit() or not (1 <= int(c) <= len(active)):
            print("Invalid choice.")
            pause()
            continue

        room = active[int(c) - 1]
        room_id = room["id"]
        game_name = room["game"]
        version = room["version"]
        status = room["status"]

        # ensure downloaded
        if not is_game_downloaded(username, game_name, version):
            clear_screen()
            banner("Game not downloaded", ok=False,
                   message=f"You need {game_name} v{version} to join/start.\nDownload now?")
            ans = ask_choice("1) Download  0) Cancel : ", {"1", "0"})
            if ans == "0":
                continue
            resp = send_request({"type": "download_game", "session": session, "game_name": game_name})
            if resp.get("status") != "ok":
                banner("Download failed", ok=False, message=resp.get("message", ""))
                pause()
                continue
            latest_version = resp.get("latest_version")
            src = PROJECT_ROOT / "server" / "game_storage" / game_name / latest_version
            dst = (DOWNLOADS_ROOT / username / game_name / latest_version)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
            banner("Download complete", ok=True, message=f"{game_name} v{latest_version} downloaded.")
            pause()
            continue  # back to list

        # actions depending on status
        if status == "waiting":
            resp = send_request({"type": "join_room", "session": session, "room_id": room_id})
            if resp.get("status") == "ok":
                wait_for_game_start(username, session, room_id)
            else:
                banner("Join room", ok=False, message=resp.get("message", str(resp)))
                pause()
        elif status == "running":
            if username in room.get("players", []):
                _start_game_client_for_room_id(username, session, room_id)
            else:
                banner("Room running", ok=False, message="Room is running and you are not a participant.")
                pause()


def best_scored_games_page():
    games, err = get_store_games()
    if games is None:
        banner("Cannot load store", ok=False, message=err)
        pause()
        return

    items = list(games.items())
    # sort by avg_rating desc, None last
    def key_fn(item):
        avg = item[1].get("avg_rating")
        return (-avg) if isinstance(avg, (int, float)) else (float("inf"))

    items.sort(key=key_fn)

    while True:
        clear_screen()
        banner("Best scored games")
        for i, (name, info) in enumerate(items, start=1):
            avg = info.get("avg_rating")
            avg_str = f"{avg:.2f}" if isinstance(avg, (int, float)) else "N/A"
            print(f"{i}. {name} | avg={avg_str} | author={info.get('owner')} | latest={info.get('latest_version')}")
        print("\n0. Back")

        c = input("Select a game to view reviews: ").strip()
        if c == "0":
            return
        if not c.isdigit() or not (1 <= int(c) <= len(items)):
            print("Invalid choice.")
            pause()
            continue
        game_name = items[int(c) - 1][0]
        view_reviews_for_game(game_name)


# =============================================== MAIN MENU =================================================

def main_menu():
    session = None
    username = None

    while True:
        if not session:
            c = welcome_page()
            if c == "1":
                u, s = page_login()  # you already have a login flow; if not, use inline
                if u and s:
                    username, session = u, s
            elif c == "2":
                page_register()  # you already have register flow; if not, use inline
            elif c == "3":
                page_ping()
            elif c == "4":
                clear_screen()
                print("Bye.")
                return
        else:
            c = home_page(username)
            
            if c == "STORE":
                browse_store_page(username, session)
            elif c == "PLAY":
                play_games_page(username, session)
            elif c == "ROOMS":
                active_rooms_page(username, session)
            elif c == "SCORES":
                best_scored_games_page()
            elif c == "LEAVE":
                leave_room(username, session)
            
            elif c.startswith("PLUGIN:"):
                # Parse the key: "PLUGIN:Global Chat:1.0.0"
                parts = c.split(":")
                plugin_name = parts[1]
                plugin_ver = parts[2]
                
                # Run it dynamically!
                run_plugin(username, plugin_name, plugin_ver)
                
            elif c == "LOGOUT":
                send_request({"type": "logout_player", "session": session})
                session, username = None, None


if __name__ == "__main__":
    ensure_connection()
    main_menu()
