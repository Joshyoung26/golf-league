"""QR codes for a join link. Byte mode, error correction M, versions 1 to 10."""

from __future__ import annotations

# Error correction M: ecc per block, group1 blocks, group1 data, group2 blocks, group2 data.
_BLOCKS = {
    1: (10, 1, 16, 0, 0),
    2: (16, 1, 28, 0, 0),
    3: (26, 1, 44, 0, 0),
    4: (18, 2, 32, 0, 0),
    5: (24, 2, 43, 0, 0),
    6: (16, 4, 27, 0, 0),
    7: (18, 4, 31, 0, 0),
    8: (22, 2, 38, 2, 39),
    9: (22, 3, 36, 2, 37),
    10: (26, 4, 43, 1, 44),
}
_ALIGN = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}
_REMAINDER = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0}

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(left: int, right: int) -> int:
    if left == 0 or right == 0:
        return 0
    return _EXP[_LOG[left] + _LOG[right]]


def _rs(data: list[int], nsym: int) -> list[int]:
    gen = [1]
    for i in range(nsym):
        gen = _mul_poly(gen, [1, _EXP[i]])
    msg = list(data) + [0] * nsym
    for i in range(len(data)):
        coef = msg[i]
        if coef == 0:
            continue
        for j, term in enumerate(gen):
            msg[i + j] ^= _mul(term, coef)
    return msg[-nsym:]


def _mul_poly(left: list[int], right: list[int]) -> list[int]:
    out = [0] * (len(left) + len(right) - 1)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            out[i + j] ^= _mul(a, b)
    return out


def _bits_of(value: int, length: int) -> list[int]:
    return [(value >> shift) & 1 for shift in range(length - 1, -1, -1)]


def _payload_bits(raw: bytes, version: int, capacity: int) -> list[int]:
    bits = _bits_of(0b0100, 4)
    bits.extend(_bits_of(len(raw), 8 if version <= 9 else 16))
    for byte in raw:
        bits.extend(_bits_of(byte, 8))
    spare = capacity - len(bits)
    bits.extend([0] * min(4, max(0, spare)))
    while len(bits) % 8:
        bits.append(0)
    pad = 0
    toggles = (0xEC, 0x11)
    while len(bits) < capacity:
        bits.extend(_bits_of(toggles[pad % 2], 8))
        pad += 1
    if len(bits) != capacity:
        raise ValueError("That join link is too long for the code.")
    return bits


def _codewords(raw: bytes, version: int) -> list[int]:
    ecc_n, n1, k1, n2, k2 = _BLOCKS[version]
    data_len = n1 * k1 + n2 * k2
    bits = _payload_bits(raw, version, data_len * 8)
    data = [int("".join(str(bit) for bit in bits[i : i + 8]), 2) for i in range(0, len(bits), 8)]
    blocks: list[tuple[list[int], list[int]]] = []
    offset = 0
    for count, size in ((n1, k1), (n2, k2)):
        for _ in range(count):
            chunk = data[offset : offset + size]
            offset += size
            blocks.append((chunk, _rs(chunk, ecc_n)))
    out: list[int] = []
    longest = max(len(chunk) for chunk, _ecc in blocks)
    for index in range(longest):
        for chunk, _ecc in blocks:
            if index < len(chunk):
                out.append(chunk[index])
    for index in range(ecc_n):
        for _chunk, ecc in blocks:
            out.append(ecc[index])
    return out


def _blank(size: int) -> tuple[list[list[int]], list[list[bool]]]:
    modules = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]
    return modules, reserved


def _mark(modules, reserved, x: int, y: int, dark: int) -> None:
    modules[y][x] = dark
    reserved[y][x] = True


def _finder(modules, reserved, ox: int, oy: int) -> None:
    for y in range(oy - 1, oy + 8):
        for x in range(ox - 1, ox + 8):
            if 0 <= x < len(modules) and 0 <= y < len(modules):
                dark = 0
                if 0 <= x - ox <= 6 and 0 <= y - oy <= 6:
                    dx, dy = x - ox, y - oy
                    dark = int(dx in (0, 6) or dy in (0, 6) or (2 <= dx <= 4 and 2 <= dy <= 4))
                _mark(modules, reserved, x, y, dark)


def _patterns(modules, reserved, version: int) -> None:
    size = len(modules)
    _finder(modules, reserved, 0, 0)
    _finder(modules, reserved, size - 7, 0)
    _finder(modules, reserved, 0, size - 7)
    for i in range(size):
        if not reserved[6][i]:
            _mark(modules, reserved, i, 6, int(i % 2 == 0))
        if not reserved[i][6]:
            _mark(modules, reserved, 6, i, int(i % 2 == 0))
    positions = _ALIGN[version]
    for cy in positions:
        for cx in positions:
            # The three corners sit on the finder patterns. The other
            # centers can sit on the timing line and still get drawn.
            if cx == 6 and cy == 6:
                continue
            if cx == 6 and cy == size - 7:
                continue
            if cx == size - 7 and cy == 6:
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    dark = int(max(abs(dx), abs(dy)) != 1)
                    _mark(modules, reserved, cx + dx, cy + dy, dark)
    for i in range(9):
        _mark(modules, reserved, 8, i, modules[i][8])
        _mark(modules, reserved, i, 8, modules[8][i])
    for i in range(8):
        _mark(modules, reserved, size - 1 - i, 8, 0)
        _mark(modules, reserved, 8, size - 1 - i, 0)
    _mark(modules, reserved, 8, size - 8, 1)
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (version << 12) | rem
        for i in range(18):
            bit = (bits >> i) & 1
            a = size - 11 + i % 3
            b = i // 3
            _mark(modules, reserved, a, b, bit)
            _mark(modules, reserved, b, a, bit)


def _place(modules, reserved, codewords: list[int], version: int) -> None:
    bits: list[int] = []
    for word in codewords:
        bits.extend(_bits_of(word, 8))
    bits.extend([0] * _REMAINDER[version])
    size = len(modules)
    index = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for x in (col, col - 1):
                if reserved[row][x]:
                    continue
                modules[row][x] = bits[index] if index < len(bits) else 0
                index += 1
        upward = not upward
        col -= 2
    if index != len(bits):
        raise ValueError("The code did not fill.")


def _masked(modules, reserved, mask: int) -> list[list[int]]:
    size = len(modules)
    out = [row[:] for row in modules]

    def hide(x: int, y: int) -> bool:
        if mask == 0:
            return (x + y) % 2 == 0
        if mask == 1:
            return y % 2 == 0
        if mask == 2:
            return x % 3 == 0
        if mask == 3:
            return (x + y) % 3 == 0
        if mask == 4:
            return (x // 3 + y // 2) % 2 == 0
        if mask == 5:
            return (x * y) % 2 + (x * y) % 3 == 0
        if mask == 6:
            return ((x * y) % 2 + (x * y) % 3) % 2 == 0
        return ((x + y) % 2 + (x * y) % 3) % 2 == 0

    for y in range(size):
        for x in range(size):
            if not reserved[y][x] and hide(x, y):
                out[y][x] ^= 1
    return out


def _format_bits(mask: int) -> int:
    data = mask  # level M is 00
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _draw_format(modules, mask: int) -> None:
    bits = _format_bits(mask)
    size = len(modules)
    positions = []
    for i in range(6):
        positions.append((8, i))
    positions.append((8, 7))
    positions.append((8, 8))
    positions.append((7, 8))
    for i in range(9, 15):
        positions.append((14 - i, 8))
    for i, (x, y) in enumerate(positions):
        modules[y][x] = (bits >> i) & 1
    for i in range(8):
        modules[8][size - 1 - i] = (bits >> i) & 1
    for i in range(8, 15):
        modules[size - 15 + i][8] = (bits >> i) & 1
    modules[size - 8][8] = 1


def _penalty(modules) -> int:
    size = len(modules)
    score = 0
    for row in modules:
        score += _runs(row)
    for x in range(size):
        score += _runs([modules[y][x] for y in range(size)])
    for y in range(size - 1):
        for x in range(size - 1):
            if modules[y][x] == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                score += 3
    pattern = [1, 0, 1, 1, 1, 0, 1]
    for row in modules:
        score += _finder_like(row, pattern)
    for x in range(size):
        score += _finder_like([modules[y][x] for y in range(size)], pattern)
    dark = sum(sum(row) for row in modules)
    percent = abs(dark * 100 / (size * size) - 50)
    score += int(percent // 5) * 10
    return score


def _runs(line: list[int]) -> int:
    score = 0
    run = 1
    for i in range(1, len(line)):
        if line[i] == line[i - 1]:
            run += 1
            if run == 5:
                score += 3
            elif run > 5:
                score += 1
        else:
            run = 1
    return score


def _finder_like(line: list[int], pattern: list[int]) -> int:
    score = 0
    width = len(pattern)
    for i in range(len(line) - width - 3):
        if line[i : i + width] == pattern and line[i + width : i + width + 4] == [0, 0, 0, 0]:
            score += 40
        if line[i : i + 4] == [0, 0, 0, 0] and line[i + 4 : i + 4 + width] == pattern:
            score += 40
    return score


def matrix(text: str) -> list[list[int]]:
    raw = text.encode("utf-8")
    version = None
    for candidate, blocks in _BLOCKS.items():
        ecc_n, n1, k1, n2, k2 = blocks
        count_bits = 8 if candidate <= 9 else 16
        if 4 + count_bits + len(raw) * 8 <= (n1 * k1 + n2 * k2) * 8:
            version = candidate
            break
    if version is None:
        raise ValueError("That join link is too long for the code.")
    size = 21 + (version - 1) * 4
    modules, reserved = _blank(size)
    _patterns(modules, reserved, version)
    _place(modules, reserved, _codewords(raw, version), version)
    best = None
    best_score = None
    for mask in range(8):
        candidate = _masked(modules, reserved, mask)
        _draw_format(candidate, mask)
        score = _penalty(candidate)
        if best_score is None or score < best_score:
            best = candidate
            best_score = score
    return best


def svg(text: str) -> str:
    modules = matrix(text)
    border = 4
    scale = 8
    size = (len(modules) + border * 2) * scale
    parts = []
    for y, row in enumerate(modules):
        for x, dark in enumerate(row):
            if dark:
                left = (x + border) * scale
                top = (y + border) * scale
                parts.append(f"M{left} {top}h{scale}v{scale}h-{scale}z")
    path = "".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}" '
        f'shape-rendering="crispEdges" role="img" aria-label="Join QR code">'
        f'<rect width="{size}" height="{size}" fill="#fffaf3"/>'
        f'<path fill="#1c241c" d="{path}"/></svg>'
    )
