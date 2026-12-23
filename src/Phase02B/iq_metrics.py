"""Numerical definitions for the v2 image-quality measurements."""
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates


def rms(a):
    return float(np.sqrt(np.mean(a * a)))


def refine(cross, dx, dy):
    """Evaluate the phase correlation near the integer peak on a 0.001 px grid."""
    spectrum = cross[...,0] + 1j*cross[...,1]
    freq = 2j*np.pi*np.fft.fftfreq(128)
    for step in (.1, .01, .001):
        axis = step*np.arange(-6,7)
        xs = np.exp(np.outer(dx+axis, freq))
        ys = np.exp(np.outer(dy+axis, freq))
        scores = (ys @ spectrum @ xs.T).real
        j,i = np.unravel_index(scores.argmax(), scores.shape)
        dx += float(axis[i])
        dy += float(axis[j])
    return round(dx, 3), round(dy, 3)


def alignment(original, reference, cx, cy):
    """Estimate displacement of original relative to reference, in pixels."""
    height, width = reference.shape
    x = min(max(cx - 64, 0), width - 128)
    y = min(max(cy - 64, 0), height - 128)
    row = dict(x=x, y=y, center_x=x+64, center_y=y+64, valid=False, dx=None, dy=None, shift=None, ratio=None)
    a = original[y:y+128, x:x+128]
    b = reference[y:y+128, x:x+128]
    gy, gx = np.gradient(b)
    row["gradient_rms"] = float(np.sqrt(np.mean(gx*gx + gy*gy)))
    if row["gradient_rms"] < 0.005:
        return dict(row, reason="low_structure")
    # An exactly tiled reference has multiple equivalent translations.
    if np.array_equal(b[:64], b[64:]) or np.array_equal(b[:,:64], b[:,64:]):
        return dict(row, reason="ambiguous_peak")
    window = np.outer(np.hanning(128), np.hanning(128))
    def transform(patch):
        return cv2.dft((patch - patch.mean()) * window, flags=cv2.DFT_COMPLEX_OUTPUT)
    cross = cv2.mulSpectrums(transform(a), transform(b), 0, conjB=True)
    mag = np.hypot(cross[..., 0], cross[..., 1])
    cross = np.divide(cross, mag[..., None], out=np.zeros_like(cross), where=mag[..., None] > 0)
    # Nyquist rows/columns have no unique real fractional phase. Exclude
    # them from both coarse and refined correlation on this even grid.
    cross[64,:,:] = 0
    cross[:,64,:] = 0
    surface = np.fft.fftshift(cv2.idft(cross, flags=cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT))
    py, px = np.unravel_index(np.argmax(surface), surface.shape)
    if max(abs(px-64), abs(py-64)) >= 4:
        return dict(row, reason="peak_outside_or_on_search_boundary")
    local = surface[60:69, 60:69].copy()
    local[py-61:py-58, px-61:px-58] = -np.inf
    runner = float(local.max())
    peak = float(surface[py, px])
    if runner <= np.finfo(float).eps or peak <= 0:
        return dict(row, reason="second_peak_unresolved")
    row["ratio"] = peak / runner
    if row["ratio"] < 1.5:
        return dict(row, reason="ambiguous_peak")
    dx, dy = refine(cross, float(px-64), float(py-64))
    return dict(row, valid=True, reason="ok", dx=dx, dy=dy, shift=float(np.hypot(dx,dy)))


def flat_metrics(a, b):
    residual = a-b
    return dict(bias=float(residual.mean()), residual_sd=float(residual.std(ddof=1)),
                rmse=rms(residual))


def flat_reference_valid(b):
    y, x = np.indices(b.shape)
    design = np.column_stack((x.ravel(), y.ravel(), np.ones(b.size)))
    fitted = design @ np.linalg.lstsq(design, b.ravel(), rcond=None)[0]
    return rms(b.ravel()-fitted) <= 0.01 and np.ptp(fitted) <= 0.02


def band(image, x, y):
    # The halo equals the largest truncated DoG radius, so the center equals
    # filtering the complete frame. Input NR, if enabled, was full-frame.
    support = image[y-8:y+72, x-8:x+72]
    filtered = (gaussian_filter(support, 0.8, radius=3, mode="reflect")
                - gaussian_filter(support, 2.0, radius=8, mode="reflect"))
    return filtered[8:-8, 8:-8]


def texture_metrics(a, b):
    energy = float(np.mean(b*b))
    if np.sqrt(energy) < 0.01:
        return dict(reason="low_reference_band_energy")
    gain = float(np.mean(a*b) / energy)
    residual = rms(a-gain*b)
    return dict(gain=gain, gain_error=abs(gain-1), band_residual=residual,
                q=residual/np.sqrt(energy), band_rmse=rms(a-b), ref_rms=np.sqrt(energy))


def edge_metrics(image, x, y, angle):
    # (x,y) is the center. Normal points from dark to light, +y downward.
    theta = np.deg2rad(angle)
    u = np.arange(-12, 12.125, 0.25)
    t = np.arange(32)[:, None] - 15.5
    xx = x + u*np.cos(theta) - t*np.sin(theta)
    yy = y + u*np.sin(theta) + t*np.cos(theta)
    profile = np.median(map_coordinates(image, [yy, xx], order=1, prefilter=False), axis=0)
    left, right = profile[u <= -8], profile[u >= 8]
    lower, upper = float(np.median(left)), float(np.median(right))
    c = upper-lower
    row = dict(contrast=c, profile=profile.tolist(), lower=lower, upper=upper)
    if c < 0.05:
        return dict(row, reason="low_or_reversed_contrast")
    if max(np.ptp(left), np.ptp(right)) > max(.01, .1*c):
        return dict(row, reason="unstable_plateau")
    normalized = (profile-lower)/c
    row.update(overshoot=float(max(0, normalized.max()-1)),
               undershoot=float(max(0, -normalized.min())))
    core = abs(u) <= 8
    z, pos = normalized[core], u[core]
    if np.maximum(0, -np.diff(z)).sum() > 0.1:
        return dict(row, reason="non_monotone")
    for threshold, key in ((.1,"t10"),(.5,"t50"),(.9,"t90")):
        equal = np.flatnonzero(z == threshold)
        rises = np.flatnonzero((z[:-1] < threshold) & (z[1:] > threshold))
        if (equal.size+rises.size != 1 or z[0] >= threshold or z[-1] <= threshold
                or np.any((z[:-1] > threshold) & (z[1:] < threshold))):
            return dict(row, reason="ambiguous_crossing")
        if equal.size:
            row[key] = float(pos[equal[0]])
        else:
            i = rises[0]
            row[key] = float(pos[i]+.25*(threshold-z[i])/(z[i+1]-z[i]))
    row["width"] = row["t90"]-row["t10"]
    return row

