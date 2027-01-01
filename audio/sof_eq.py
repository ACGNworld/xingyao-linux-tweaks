"""P916F-PTL stereo speaker equalizer, SOF IPC4 at 48 kHz."""
import cmath
import math
import struct

# Center frequency, Q, gain (None = high-pass). Cuts precede the final lift.
BANDS = (
    (150, .72, None), (3190, .91, -7.0), (2110, 1.95, -5.25),
    (4220, 1.23, -4.6), (1190, 1.5, -.55), (11200, .83, -3.4),
    (238, 1.05, -2.2), (700, 1.1, 1.15),
)


def biquad(freq, q, gain):
    w = math.tau * freq / 48000
    c, a = math.cos(w), math.sin(w) / (2 * q)
    scale = 10 ** ((gain or 0) / 40)
    if gain is None:
        b0, b1, b2 = (1 + c) / 2, -1 - c, (1 + c) / 2
    else:
        b0, b1, b2 = 1 + a * scale, -2 * c, 1 - a * scale
    # SOF DF2T order: negated feedback, reversed numerator, shift, Q2.14 gain.
    coeff = [round(v / (1 + a / scale) * 2**30)
             for v in (a / scale - 1, 2 * c, b2, b1, b0)]
    a2, a1 = (x / 2**30 for x in coeff[:2])
    if max(abs((a1 + s * cmath.sqrt(a1*a1 + 4*a2)) / 2) for s in (-1, 1)) >= 1:
        raise ValueError("量化后滤波器不稳定")
    return coeff + [0, 16384]


def build(stock):
    """Reuse the installed IPC4 ABI header and stereo response assignment."""
    if (len(stock) != 128 or stock[8:12] != b"SOF4" or
            struct.unpack_from("<9I", stock, 40) != (88, 2, 1, 0, 0, 0, 0, 0, 0)):
        raise ValueError("不支持的 SOF IPC4 IIR 格式")
    sections = [biquad(*band) for band in BANDS]
    for i in (2, 3, 4):
        sections[0][i] = round(sections[0][i] * 10**(-.7 / 20))
    # Check the intermediate stages too: the DSP uses saturating arithmetic.
    for f in range(10, 24000, 5):
        z = cmath.exp(-1j * math.tau * f / 48000)
        y = 1
        for section in sections:
            a2, a1, b2, b1, b0 = (v / 2**30 for v in section[:5])
            y *= (b0 + b1*z + b2*z*z) / (1 - a1*z - a2*z*z)
            if abs(y) >= .96:
                raise ValueError(f"{f} Hz 余量不足")
    n = len(sections)
    data = bytearray(stock[:100]) + b"".join(struct.pack("<7i", *v) for v in sections)
    if not 1 <= n <= 11 or len(data) > 1024:
        raise ValueError("超出 SOF IIR 容量")
    for offset, value in ((4, len(data)-8), (16, len(data)-40), (40, len(data)-40),
                          (76, n), (80, n)):
        struct.pack_into("<I", data, offset, value)
    return bytes(data)
