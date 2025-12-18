import os
import socket

# ================== NETWORK CONFIG ==================
HOST_BIND_IP = "0.0.0.0"

def get_connection_ip():
    # 1. Manual Override (Best for weird setups)
    if os.getenv("HW3_SERVER_IP"):
        return os.getenv("HW3_SERVER_IP")

    # 2. Hostname Detection
    SERVER_HOSTNAME = "linux1"       # The name in your prompt
    #SERVER_LAN_IP   = "10.1.14.11"   # The private IP you just found
    SERVER_LAN_IP   = "140.113.17.11"


    try:
        current_hostname = socket.gethostname()
        if current_hostname == SERVER_HOSTNAME:
            return "127.0.0.1"       # I am the server -> use localhost
        else:
            return SERVER_LAN_IP     # I am a client -> use the server's LAN IP
    except:
        return "127.0.0.1"

HOST_PUBLIC_IP = get_connection_ip()

DEV_PORT   = 10104
LOBBY_PORT = 16690
CHAT_PORT = 13104
GAME_PORT_RANGE = (16691, 17000)