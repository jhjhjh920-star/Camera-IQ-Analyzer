"""Bounded, single-snapshot input for QC and CLI."""
import hashlib
import io
import os
import struct
from contextlib import ExitStack

import numpy as np
from PIL import Image

MAX_BYTES = 64_000_000
MAX_PIXELS = 24_000_000
DEFAULT_BUDGET = 1024 * 1024**2


def luma(rgb):
    return (rgb[...,0]*.2126 + rgb[...,1]*.7152 + rgb[...,2]*.0722)/255.


def header(stream, minimum):
    size = os.fstat(stream.fileno()).st_size
    if size > MAX_BYTES:
        raise ValueError("file_size")
    data = stream.read(33)
    if len(data) < 33 or data[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
        raise ValueError("png_header")
    width, height, bits, color = struct.unpack(">IIBB", data[16:26])
    if (bits, color) != (8, 2):
        raise ValueError("rgb8_required")
    if min(width, height) < minimum or width*height > MAX_PIXELS:
        raise ValueError("resolution")
    return width, height, size, data


def decode(data, shape):
    with Image.open(io.BytesIO(data)) as image:
        if image.size != shape or image.mode != "RGB" or image.format != "PNG":
            raise ValueError("decoded_format")
        meta = image.info
        if ("icc_profile" in meta or "transparency" in meta or image.n_frames != 1
                or abs(meta.get("gamma", .45455)-.45455) > .001):
            raise ValueError("profile_or_animation")
        image.verify()
    with Image.open(io.BytesIO(data)) as image:
        rgb = np.asarray(image)
    if rgb.dtype != np.uint8 or rgb.shape != (shape[1],shape[0],3):
        raise ValueError("decoded_shape")
    return rgb, meta


def read_pair(original, reference, item=None, budget=DEFAULT_BUDGET, minimum=384):
    with ExitStack() as stack:
        files = [stack.enter_context(path.open("rb")) for path in (original,reference)]
        headers = [header(stream, minimum) for stream in files]
        w,h = headers[0][:2]
        if headers[1][:2] != (w,h):
            raise ValueError("shape_mismatch")
        # Admission estimate for two RGB buffers, float64 planes, masks and scratch.
        estimate = 128*1024**2 + 80*w*h + 2*sum(x[2] for x in headers)
        if estimate > budget:
            raise ValueError(f"memory_budget estimated={estimate} budget={budget}")
        bodies = []
        for stream, (_,_,size,prefix) in zip(files, headers):
            stream.seek(0)
            data = stream.read(size)
            if len(data) != size or data[:33] != prefix or stream.read(1):
                raise ValueError("input_changed")
            bodies.append(data)
    hashes = [hashlib.sha256(data).hexdigest() for data in bodies]
    if item is not None:
        expected = [item["original"],item["reference"]]
        if hashes == expected[::-1]:
            raise ValueError("roles_swapped")
        if hashes != expected:
            raise ValueError("image_hash_mismatch")
    result = []
    for data, digest in zip(bodies, hashes):
        rgb, meta = decode(data, (w,h))
        info = dict(sha256=digest, bytes=len(data), width=w, height=h, bits=8,
                    color_type=2, dtype="uint8", channels="RGB", shape=list(rgb.shape),
                    gamma=meta.get("gamma"), srgb_intent=meta.get("srgb"),
                    tags={k:str(meta[k]) for k in ("srgb","gamma") if k in meta},
                    estimated_bytes=estimate, budget_bytes=budget)
        result.append((rgb, info))
    return result
