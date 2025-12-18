import socket
import json
import os
import io
import zipfile
from shared.config import HOST_PUBLIC_IP, DEV_PORT
from shared.framing import send_lp_json, recv_lp_json, send_bytes

CURRENT_DEV_HOST = HOST_PUBLIC_IP

# ============================= UI HELPERS =============================
def clear_screen():
    os.system("clear" if os.name != "nt" else "cls")

def pause(msg="Press Enter to continue..."):
    try:
        input(msg)
    except EOFError:
        pass

def ask_choice(valid, prompt="Choose: "):
    valid = set(valid)
    while True:
        c = input(prompt).strip()
        if c in valid:
            return c
        print("Invalid choice.")
        pause()

def banner(title, ok=None, message=""):
    """
    ok: True/False/None
    """
    clear_screen()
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


# ============================ GENERAL HELPERS =================================
def ping_server():
    resp = send_request({"type": "ping"})
    if resp.get("status") == "ok":
        banner("Server reachable", ok=True, message=resp.get("message",""))
    else:
        banner("Ping failed", ok=False, message=resp.get("message",""))

def safe_logout(session):
    if not session:
        return
    try:
        send_request({"type": "logout_dev", "session": session})
    except Exception:
        pass

def pick_my_game(session, title="Select a game"):
    resp = send_request({"type": "list_my_games", "session": session})
    if resp.get("status") != "ok":
        banner("Cannot list your games", ok=False, message=resp.get("message",""))
        pause()
        return None

    games = resp.get("games", [])
    if not games:
        banner("No games found", ok=False, message="You haven't uploaded any games yet.")
        pause()
        return None

    clear_screen()
    print(f"=== {title} ===\n")
    for i, g in enumerate(games, start=1):
        status = "ACTIVE" if g.get("active", True) else "TAKEN DOWN"
        print(f"{i}. {g['name']}  [{status}]  latest={g.get('latest_version')}")
        desc = g.get("description","")
        if desc:
            print(f"   {desc}")
    print("\n0. Cancel")

    while True:
        c = input("Choose a number: ").strip()
        if c == "0":
            return None
        if c.isdigit():
            idx = int(c)
            if 1 <= idx <= len(games):
                return games[idx-1]["name"]
        print("Invalid choice.")

def send_request(obj):
    try:
        with socket.create_connection((CURRENT_DEV_HOST, DEV_PORT)) as s:
            send_lp_json(s, obj)
            resp = recv_lp_json(s)
            if resp is None:
                return {"status": "error", "message": "empty response from server"}
            return resp
    except ConnectionRefusedError:
        return {"status": "error", "message": "cannot connect to lobby server"}
    except Exception as e:
        return {"status": "error", "message": f"exception: {e}"}

def upload_game_flow(sock, session, game_name, version, description, local_path):
    """
    Handles the full upload process:
    1. Zips the local folder.
    2. Sends the upload request (JSON).
    3. Waits for 'ready_to_receive'.
    4. Sends the zip bytes.
    """
    
    # 1. Zip the local folder into memory
    print(f"Compressing {local_path}...")
    mem_zip = io.BytesIO()
    
    if not os.path.exists(local_path):
        return "Error: Local path does not exist."

    with zipfile.ZipFile(mem_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(local_path):
            for file in files:
                full_path = os.path.join(root, file)
                # Compute relative path for the zip archive
                rel_path = os.path.relpath(full_path, start=local_path)
                zf.write(full_path, arcname=rel_path)
    
    zip_data = mem_zip.getvalue()
    print(f"Compressed size: {len(zip_data)} bytes")

    # 2. Send JSON Request
    req = {
        "type": "upload_game",
        "session": session,
        "game_name": game_name,
        "version": version,
        "description": description,
        "file_size": len(zip_data)
    }
    send_lp_json(sock, req)

    # 3. Wait for Server Readiness
    resp = recv_lp_json(sock)
    if not resp or resp.get("status") != "ready_to_receive":
        return f"Server rejected upload: {resp.get('message') if resp else 'No response'}"

    # 4. Send Binary Data
    print("Uploading data...")
    send_bytes(sock, zip_data)

    # 5. Get Final Confirmation
    final_resp = recv_lp_json(sock)
    if final_resp and final_resp.get("status") == "ok":
        return "Success: Game uploaded."
    else:
        return f"Upload failed: {final_resp.get('message')}"

def dev_page_welcome():
    clear_screen()
    print(f"==================== Welcome Developer! ====================")
    print("1. Login")
    print("2. Register")
    print("3. Ping server")
    print("4. Exit")
    print("=" * 60)
    return ask_choice(["1","2","3","4"])

def dev_page_main(username):
    clear_screen()
    print(f"========== Developer Panel (logged in as: {username}) ==========")
    print("1. Upload new game/plugin        (D1)")
    print("2. Update existing game version  (D2)")
    print("3. Take down game                (D3)")
    print("4. Ping server")
    print("5. Logout")
    print("6. Exit")
    print("=" * 60)
    return ask_choice(["1","2","3","4","5","6"])

def developer_main_loop():
    session = None
    username = None

    try:
        while True:
            if not session:
                c = dev_page_welcome()

                if c == "1":  # login
                    u = input("Username: ").strip()
                    p = input("Password: ").strip()
                    resp = send_request({"type": "login_dev", "username": u, "password": p})
                    if resp.get("status") == "ok":
                        session = resp["session"]
                        username = u
                        banner("Logged in succesfully", ok=(resp.get("status")=="ok"), message=resp.get("message",""))
                    else:
                        banner("Login failed", ok=False, message=resp.get("message",""))
                    pause()

                elif c == "2":  # register
                    u = input("Username: ").strip()
                    p = input("Password: ").strip()
                    resp = send_request({"type": "register_dev", "username": u, "password": p})
                    banner("Register " + ("successful" if resp.get("status")=="ok" else "failed"),
                        ok=(resp.get("status")=="ok"), message=resp.get("message",""))
                    pause()

                elif c == "3":  # ping
                    ping_server()
                    pause()

                else:  # exit
                    clear_screen()
                    print("Bye.")
                    return

            else:   
                choice = dev_page_main(username)
                    
                if choice == "1": # UPLOAD GAME
                    game_name = input("Game name: ").strip()
                    version = input("Version (e.g. 1.0.0): ").strip()
                    desc = input("Description: ").strip()
                    print("Enter local path to game folder (relative to project root is OK).")
                    local_path = input("Local path: ").strip()

                    # Connect manually so we can keep the socket open for the flow
                    try:
                        print(f"Connecting to {CURRENT_DEV_HOST}:{DEV_PORT}...")
                        with socket.create_connection((CURRENT_DEV_HOST, DEV_PORT)) as sock:
                            # CALL THE HELPER FUNCTION HERE
                            result_msg = upload_game_flow(
                                sock, 
                                session, 
                                game_name, 
                                version, 
                                description=desc, 
                                local_path=local_path
                            )
                            
                        # Check result string to see if it succeeded
                        is_success = result_msg.startswith("Success")
                        banner("Upload finished", ok=is_success, message=result_msg)
                        
                    except Exception as e:
                        banner("Upload Error", ok=False, message=str(e))
                        
                    pause()

                elif choice == "2": # UPDATE GAME
                    game_name = pick_my_game(session, title="Update which game?")
                    if not game_name:
                        banner("Cancelled", ok=None)
                        pause()
                        continue

                    version = input("New version: ").strip()
                    desc = input("Description of update: ").strip()
                    print("Enter local path to new version (relative to project root is OK).")
                    local_path = input("Local path: ").strip()

                    if not os.path.exists(local_path):
                        banner("Error", ok=False, message="Local path not found")
                        pause()
                        continue

                    # Connect manually to keep socket open for file transfer
                    try:
                        print(f"Connecting to {CURRENT_DEV_HOST}:{DEV_PORT}...")
                        with socket.create_connection((CURRENT_DEV_HOST, DEV_PORT)) as sock:
                            
                            # 1. Zip the folder
                            print(f"Compressing {local_path}...")
                            mem_zip = io.BytesIO()
                            with zipfile.ZipFile(mem_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
                                for root, dirs, files in os.walk(local_path):
                                    for file in files:
                                        full_path = os.path.join(root, file)
                                        rel_path = os.path.relpath(full_path, start=local_path)
                                        zf.write(full_path, arcname=rel_path)
                            zip_data = mem_zip.getvalue()

                            # 2. Send Update Request (Type="update_game")
                            req = {
                                "type": "update_game",
                                "session": session,
                                "game_name": game_name,
                                "version": version,
                                "description": desc,
                                "file_size": len(zip_data)
                            }
                            send_lp_json(sock, req)

                            # 3. Wait for Ready
                            resp = recv_lp_json(sock)
                            if resp and resp.get("status") == "ready_to_receive":
                                # 4. Send Bytes
                                print("Uploading data...")
                                send_bytes(sock, zip_data)
                                
                                # 5. Final Result
                                final = recv_lp_json(sock)
                                banner("Update finished", ok=(final.get("status")=="ok"), message=final.get("message"))
                            else:
                                banner("Update failed", ok=False, message=resp.get("message") if resp else "No response")
                                
                    except Exception as e:
                        banner("Update Error", ok=False, message=str(e))
                        
                    pause()

                elif choice == "3":
                    game_name = pick_my_game(session, title="Take down which game?")
                    if not game_name:
                        banner("Cancelled", ok=None)
                        pause()
                        continue
                        
                    resp = send_request({
                        "type": "take_down_game",
                        "session": session,
                        "game_name": game_name
                    })

                    banner("Take-down finished", ok=(resp.get("status")=="ok"), message=resp.get("message",""))
                    pause()

                elif choice == "4":  # ping
                    ping_server()
                    pause()

                elif choice == "5": #logout
                    resp = send_request({"type": "logout_dev", "session": session})
                    session = None
                    username = None
                    banner("Logged out", ok=(resp.get("status")=="ok"), message=resp.get("message",""))
                    pause()

                else: # EXIT
                    safe_logout(session)
                    clear_screen()
                    print("Bye.")
                    return
    except KeyboardInterrupt:
        clear_screen()
        print("Interrupted by user.")
    finally:
        safe_logout(session)

def ensure_connection():
    global CURRENT_DEV_HOST
    print(f"Connecting to Developer Server at {CURRENT_DEV_HOST}:{DEV_PORT}...")
    try:
        with socket.create_connection((CURRENT_DEV_HOST, DEV_PORT), timeout=3):
            print(f"[SUCCESS] Connected to {CURRENT_DEV_HOST}")
            return
    except (socket.timeout, ConnectionRefusedError, OSError):
        print(f"\n[!] Could not connect to {CURRENT_DEV_HOST}")
        new_ip = input("Server IP (or Enter for localhost): ").strip()
        if new_ip:
            CURRENT_DEV_HOST = new_ip
        else:
            CURRENT_DEV_HOST = "127.0.0.1"
        ensure_connection()

if __name__ == "__main__":
    ensure_connection()
    developer_main_loop()
