import socket
import threading
import sys
import os
from pathlib import Path

# Add project root to sys.path to import shared
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR))

from shared.config import HOST_BIND_IP, CHAT_PORT

clients = []
clients_lock = threading.Lock()

def broadcast(message, sender_conn):
    with clients_lock:
        for c in clients:
            if c != sender_conn:
                try:
                    c.sendall(message)
                except:
                    pass

def handle_client(conn, addr):
    print(f"[CHAT] New connection: {addr}")
    user_name = "Unknown"
    with clients_lock:
        clients.append(conn)
    
    try:
        conn.sendall(b"Welcome to Global Chat! Enter username: ")
        user_name = conn.recv(1024).decode('utf-8').strip()
        
        msg = f"\n>>> {user_name} has joined <<<\n".encode('utf-8')
        broadcast(msg, conn)
        
        while True:
            data = conn.recv(1024)
            if not data: break
            text = data.decode('utf-8').strip()
            if not text: continue
            
            broadcast(f"[{user_name}]: {text}\n".encode('utf-8'), conn)
            
    except:
        pass
    finally:
        with clients_lock:
            if conn in clients:
                clients.remove(conn)
        conn.close()

def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    # USE CONFIG HERE
    s.bind((HOST_BIND_IP, CHAT_PORT)) 
    s.listen()
    print(f"[CHAT] Chat Service listening on {HOST_BIND_IP}:{CHAT_PORT}")
    
    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()

if __name__ == "__main__":
    main()