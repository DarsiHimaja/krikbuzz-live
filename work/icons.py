import struct
import zlib
from pathlib import Path

def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

def icon(size):
    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            a, b = x / size * 100, y / size * 100
            radius = ((a - 50) ** 2 + (b - 50) ** 2) ** .5
            seam = abs((a + b) - 100) < 2 and radius < 33
            color = (183, 246, 92) if abs(radius - 33) < 2.5 or seam else (23, 37, 31)
            pixels.extend(color)
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")

for size in (192, 512):
    (Path(__file__).resolve().parent.parent / "frontend" / "public" / f"icon-{size}.png").write_bytes(icon(size))
