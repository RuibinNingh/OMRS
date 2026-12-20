"""打印测试共用的合成长图。"""
import struct
import zlib


def _png(width, height, pix):
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend(pix(x, y))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def _tall_figure(width=600, height=1600, band=80, gap=25):
    """条纹长图：每 band 行有 (band-gap) 行墨、gap 行空白缝，供切片找白缝。"""
    def pix(x, y):
        inside = 30 < x < width - 30 and (y % band) < band - gap
        return (20, 20, 20) if inside and ((x // 10) + (y // 5)) % 3 else (255, 255, 255)
    return _png(width, height, pix)
