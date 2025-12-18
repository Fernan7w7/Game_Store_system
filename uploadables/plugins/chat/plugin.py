import socket
import threading
import sys

# === USE THE SHARED CONFIG TRICK ===
from shared.config import HOST_PUBLIC_IP, CHAT_PORT

HOST = HOST_PUBLIC_IP  # Will be "140.113.17.11" on client, "127.0.0.1" on server
PORT = CHAT_PORT
# ===================================

def receive_messages(sock):
    while True:
        try:
            data = sock.recv(1024)
            if not data:
                print("\n[Disconnected]")
                break
            sys.stdout.write(f"\r{data.decode('utf-8')}\n> ")
            sys.stdout.flush()
        except:
            break

def run():
    print("="*40)
    print(f"   GLOBAL CHAT (Connecting to {HOST}:{PORT})")
    print("="*40)
    
    my_user = input("Enter handle: ").strip()
    if not my_user: return

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect((HOST, PORT))
        
        # Handshake
        print(s.recv(1024).decode('utf-8')) # Welcome
        s.sendall(my_user.encode('utf-8'))  # Send Name
        
        # Listener
        threading.Thread(target=receive_messages, args=(s,), daemon=True).start()
        
        while True:
            msg = input("> ")
            if msg.lower() == "exit": break
            s.sendall(msg.encode('utf-8'))
            
    except Exception as e:
        print(f"Connection Error: {e}")
        input("Press Enter...")
    finally:
        s.close()