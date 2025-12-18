import sys
import subprocess
import importlib

def require_package(package_name):
    try:
        # Try to import it
        return importlib.import_module(package_name)
    except ImportError:
        print(f"\n[*] Game requires '{package_name}'. Installing it now...")
        print("    (This only happens once)\n")
        try:
            # Run pip install automatically
            subprocess.check_call([sys.executable, "-m", "pip", "install", package_name])
            print(f"[*] {package_name} installed successfully! Starting game...\n")
            
            # Import it again now that it exists
            return importlib.import_module(package_name)
        except Exception as e:
            print(f"[!] Critical Error: Could not install {package_name}.")
            print(f"    Reason: {e}")
            input("Press Enter to exit...")
            sys.exit(1)

# Use the function to load pygame
pygame = require_package("pygame")


import threading
import pygame
import socket
import json
import time

# --- CONFIG ---
GRID_SIZE = 8
TILE_SIZE = 60
MARGIN = 5
WINDOW_SIZE = GRID_SIZE * (TILE_SIZE + MARGIN) + MARGIN
COLORS = [
    (255, 100, 100), # P0: Red
    (100, 255, 100), # P1: Green
    (100, 100, 255), # P2: Blue
    (255, 255, 100), # P3: Yellow
]
BG_COLOR = (30, 30, 30)
EMPTY_COLOR = (200, 200, 200)

# State
GRID = [[-1 for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]
MY_ID = -1
GAME_OVER = False
WINNER_TXT = ""

def net_thread(sock):
    global MY_ID, GAME_OVER, WINNER_TXT
    while True:
        try:
            header = sock.recv(4)
            if not header: break
            length = int.from_bytes(header, byteorder='big')
            body = sock.recv(length).decode('utf-8')
            msg = json.loads(body)

            if msg["type"] == "welcome":
                MY_ID = msg["id"]
                print(f"I am Player {MY_ID}")
            
            elif msg["type"] == "update":
                GRID[msg["r"]][msg["c"]] = msg["owner"]
            
            elif msg["type"] == "game_over":
                GAME_OVER = True
                scores = msg["scores"] # dict of "player_id": count
                # Find winner
                best_p = -1
                best_s = -1
                for pid, score in scores.items():
                    if score > best_s:
                        best_s = score
                        best_p = int(pid)
                
                if best_p == MY_ID:
                    WINNER_TXT = "VICTORY!"
                else:
                    WINNER_TXT = f"Player {best_p} Wins!"
                break
                
        except Exception as e:
            print(f"Net error: {e}")
            break

def main():
    if len(sys.argv) < 3:
        print("Usage: client.py <host> <port>")
        return

    host = sys.argv[1]
    port = int(sys.argv[2])

    # Network Setup
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect((host, port))
    except Exception as e:
        print(f"Connection failed: {e}")
        return

    threading.Thread(target=net_thread, args=(s,), daemon=True).start()

    # Pygame Setup
    pygame.init()
    screen = pygame.display.set_mode((WINDOW_SIZE, WINDOW_SIZE))
    pygame.display.set_caption("Pixel War - Waiting for players...")
    font = pygame.font.SysFont("Arial", 40, bold=True)
    clock = pygame.time.Clock()

    running = True
    while running:
        # 1. Event Handling
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and not GAME_OVER:
                # Calculate grid pos
                mx, my = pygame.mouse.get_pos()
                c = mx // (TILE_SIZE + MARGIN)
                r = my // (TILE_SIZE + MARGIN)
                
                if 0 <= c < GRID_SIZE and 0 <= r < GRID_SIZE:
                    # Optimistic update (optional)
                    # Send click to server
                    req = json.dumps({"type": "click", "r": r, "c": c}).encode('utf-8')
                    s.sendall(len(req).to_bytes(4, byteorder='big') + req)

        # 2. Drawing
        screen.fill(BG_COLOR)
        
        if MY_ID != -1:
             pygame.display.set_caption(f"Pixel War | You are Player {MY_ID} ({['Red','Green','Blue','Yellow'][MY_ID]})")

        for r in range(GRID_SIZE):
            for c in range(GRID_SIZE):
                owner = GRID[r][c]
                color = EMPTY_COLOR
                if owner != -1:
                    color = COLORS[owner % len(COLORS)]
                
                rect = [
                    (TILE_SIZE + MARGIN) * c + MARGIN,
                    (TILE_SIZE + MARGIN) * r + MARGIN,
                    TILE_SIZE,
                    TILE_SIZE
                ]
                pygame.draw.rect(screen, color, rect)

        if GAME_OVER:
            # Darken screen
            s_surf = pygame.Surface((WINDOW_SIZE, WINDOW_SIZE))
            s_surf.set_alpha(200)
            s_surf.fill((0,0,0))
            screen.blit(s_surf, (0,0))
            
            # Show Text
            txt = font.render(WINNER_TXT, True, (255, 255, 255))
            screen.blit(txt, (WINDOW_SIZE//2 - txt.get_width()//2, WINDOW_SIZE//2 - txt.get_height()//2))

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    s.close()

if __name__ == "__main__":
    main()
