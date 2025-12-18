import socket
import sys
import os

# Add project root to sys.path so we can import 'shared'
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from shared.config import HOST_BIND_IP, LOBBY_PORT, DEV_PORT
from shared.framing import send_lp_json, recv_lp_json

# Force localhost for injection to bypass external IP firewall issues on the server
TARGET_HOST = "127.0.0.1"

def register_user(username, password, is_dev=False):
    # CRITICAL: Developers must register via DEV_PORT, Players via LOBBY_PORT
    target_port = DEV_PORT if is_dev else LOBBY_PORT
    role = "Developer" if is_dev else "Player"
    request_type = "register_dev" if is_dev else "register_player"
    
    print(f"[*] Registering {role} '{username}' at {TARGET_HOST}:{target_port}...")
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(2)
    
    try:
        sock.connect((TARGET_HOST, target_port))
        
        req = {
            "type": request_type,
            "username": username,
            "password": password
        }
        
        send_lp_json(sock, req)
        resp = recv_lp_json(sock)
        
        if resp and resp.get("status") == "ok":
            print(f"    -> Success")
        else:
            print(f"    -> Failed: {resp.get('message') if resp else 'No response'}")
            
    except Exception as e:
        print(f"    -> Error: {e}")
    finally:
        sock.close()

if __name__ == "__main__":
    print(f"=== Injecting Users ===")
    
    # 1. Inject Developers (Port 10104)
    register_user("dev01", "123", is_dev=True)
    register_user("dev02", "123", is_dev=True)

    # 2. Inject Players (Port 12690)
    for i in range(1, 11):
        register_user(f"p{i}", "123", is_dev=False)
        
    print("\n=== Done ===")