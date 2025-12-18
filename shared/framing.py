import json
import struct
import socket
from typing import Any, Optional

MAX_LEN = 65536  # 64 KiB

# shared/framing.py

def send_bytes(sock: socket.socket, data: bytes) -> None:
    """
    Sends raw bytes. Prefixed with 4-byte length.
    Useful for sending large files (zipped).
    """
    # 1. Send the size of the data
    size_header = struct.pack("!I", len(data))
    sock.sendall(size_header)
    
    # 2. Send the data itself
    sock.sendall(data)

def recv_bytes(sock: socket.socket) -> Optional[bytes]:
    """
    Receives raw bytes based on a 4-byte length prefix.
    """
    # 1. Read the length (4 bytes)
    hdr = _recv_exact(sock, 4)
    if hdr is None:
        return None
    (length,) = struct.unpack("!I", hdr)
    
    # 2. Read the actual data
    # or huge files (100MB+), we would loop this in chunks
    # to avoid memory errors
    return _recv_exact(sock, length)

def _recv_exact(sock: socket.socket, n: int) -> Optional[bytes]:
    """Receive exactly n bytes or return None if connection closed early."""
    chunks = []
    got = 0
    while got < n:
        chunk = sock.recv(n - got)
        if not chunk:
            return None
        chunks.append(chunk)
        got += len(chunk)
    return b"".join(chunks)

def send_lp_json(sock: socket.socket, obj: Any) -> None:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_LEN:
        raise ValueError(f"message too large: {len(body)} > {MAX_LEN}")
    hdr = struct.pack("!I", len(body))  # uint32 big-endian
    sock.sendall(hdr + body)

def recv_lp_json(sock: socket.socket) -> Optional[Any]:
    hdr = _recv_exact(sock, 4)
    if hdr is None:
        return None
    (length,) = struct.unpack("!I", hdr)
    if length <= 0 or length > MAX_LEN:
        raise ValueError(f"invalid length: {length}")
    body = _recv_exact(sock, length)
    if body is None:
        return None
    return json.loads(body.decode("utf-8"))
