# Network Programming - Homework 3: Game Store System
**Name:** Fernando Centurion  
**Student ID:** 112550104

## Overview
This project implements a complete Game Store System including a Developer Platform, Player Lobby, and Multiplayer functionality. The system is designed to allow developers to upload games (CLI or GUI) and players to download, update, and play them in real-time rooms.

To ensure a smooth demo experience, the entire setup has been scripted to minimize manual configuration.

## Prerequisites
* **Python 3.10+**
* **Virtual Environment (venv)**: The system automatically creates and manages a `venv` to ensure dependencies are isolated and correct.
* **Pygame** (Required for GUI clients) -> if not installed now it will be automated later (in the venv)

## Environment Setup
We utilize 3 distinct environments for the demo:
1. 1 **Linux 1 (Server)**: Hosting the Database and Lobby Servers.
2. 2 **Linux 1 (Clients)**: Used for Data Injection and Developer operations.
3.  **Local Machine (Local)**: Used for running 4 concurrent Player Clients (GUI) to demonstrate multiplayer synchronization.

### note: all the general port/ip configuration is inside the shared/config.py file 

---

## 0. Server Initialization (Linux 1)
*Open a terminal on **Linux 1** and navigate to the project root.*

Start the backend services (DB Server + Lobby Server):
```bash
./start_server.sh
```

_Keep this terminal open to monitor server logs._

---
## 1. Developer Flow & Data Injection (Linux 1)

_Open a new terminal on **Linux 1**

### A. Inject Test Data

Instead of manually registering 10 users, run this script to populate the database:

```bash
python3 tools/inject_users.py
```

> **Created Data:**
> - **Developers:** `dev01`, `dev02` (Pass: `123`)
> - **Players:** `p1` to `p10` (Pass: `123`)

### B. Start Developer Client

Launch the developer interface: (linux machine for simplicity)
```bash
./start_developer.sh
```
1.  **Login**: Use `dev01` / `123`.

2.  **Upload Game (D1)**:
    - Select **Upload Game**    
    - **Name:** `Rock Paper Scissors`
    - **Version:** `1.0.0`
    - **Description:** "A classic 2-player CLI game."
    - **Path:** Select `uploadables/games/rps`

---
## 2. Player Flow: CLI Game (Local Machine)

_Open **2 separate terminals** on your **local machine**._

### Terminal A (Player 1)

```
./start_player.sh
```

_(First run may be slow as `venv` is created)_

1. **Login** as `p1` / `123`
2. **Store**: Browse and **Download** `Rock Paper Scissors`.
3. **Play**: Go to "Play Games" -> Select RPS -> **Create Room**.
4. _Wait for player..._

### Terminal B (Player 2)
```
./start_player.sh
```

- **Login** as `p2` / `123`.
- **Store**: Browse and **Download** `Rock Paper Scissors` (Auto-update check).
- **Play**: Go to "Play Games" -> Select RPS -> **Join Room**.
- **Result**: The game launches automatically for both players in CLI mode.
---
GO BACK TO THE DEVELOPER CLIENT
3. **Update Game (D2)**:
    - Select **Update Game**.
    - Choose `Rock Paper Scissors`.
    - **New Version:** `1.0.1`
    - **New Description:** "Updated version with bug fixes."
    - (Re-select the same path `uploadables/games/rps`).

Now go back to your players update only one of them and try to get a match with not matching versions.

---
## 3. Uploading GUI Game (Local Machine)

_Go back to a Developer terminal (or use Local Developer Client)._

1. **Login** as `dev01`.
2. **Upload Game**:
    - **Name:** `Pixel Wars`
    - **Version:** `1.0.0`
    - **Description:** pixel battle royale
    - **Path:** `uploadables/games/pixel_wars`
    - - **type:** GUI / Multiplayer (4 players)
---
## 4. Multiplayer GUI Demo (Local Machine)

_Open **4 separate terminals** locally for the "Pixel Wars" Battle._ You can use the two recently used in rock paper scissors and add two more.

1. **Launch 4 Clients**: Run `./start_player.sh` in all 4 terminals.
2. **Login**: Log in as `p1`, `p2`, `p3`, and `p4` (Pass: `123`).
3. **Download**: On all clients, go to Store -> Download **Pixel Wars**.
4. **Host**: Player 1 creates a room for Pixel Wars.
5. **Join**: Players 2, 3, and 4 join Player 1's room.
6. **Start**: Once the room is full (4/4), the game launches automatically.
    - **Objective**: Color the most pixels before the 30s timer runs out.
    - _Demonstrates synchronization and concurrent input handling._

---

## 5. Reviews & Ratings

### A. Leave Ratings (Player Client)
1. On any player's client, go to **Store**.
2. Select **Pixel Wars**.
3. Select **Submit Review**: Give it 5 stars and a comment "I won!".
4. Select **View Reviews**: You will see your review alongside the injected opinions.


### B. Check Ratings (Player Client)
1. On any player's client, go to **Store**.
2. Select **Pixel Wars**.
3. Select **View Reviews**: You will see your review alongside other opinions if you add them.

---

## 6. Developer Takedown (D3)

1. Go to the **Developer Client** (`dev01`).
2. Select **Remove/Takedown Game**.
3. Choose `Rock Paper Scissors`.
4. **Verify**: Go to a Player Client -> Store. The game should no longer be listed.
The player will also not be able to create a game even if they have already downloaded it.
---

## 7. Bonus: Plugin System

1. In Developer Client, select **Upload Game** (Plugins are treated as add-ons).
2. **Name:** `[PLUGIN] Global Chat` (Prefix is important).
3. **Path:** `uploadables/plugins/chat`.
4. **Player Side**: Players can now see and enable this plugin in their store to enable global chat features -> main menu -> global chat to test it.

---

## 8. Cleanup

Select **Logout** on all clients. Stop the server with `Ctrl+C`.

