"""Optical and sensor model of the SWIFT imager, used to degrade wing images.

Optics: incoherent imaging through a circular pupil (numerical aperture NA) with
defocus, scalar paraxial theory. The OTF is the autocorrelation of the pupil,
computed numerically once per (NA, defocus) and applied in the Fourier domain.
Sensor: Poisson photon noise plus Gaussian read noise at the classifier sampling.
"""
import numpy as np
from scipy.ndimage import zoom

WAVELENGTH_UM = 0.55            # white LED, centre of the visible band
F_NYQUIST_LPMM = 89.8           # classifier sampling, Week 2 (delta = 5.57 um)


def mtf_diffraction(f_lpmm, na, wl_um=WAVELENGTH_UM):
    """Closed form MTF of an aberration-free circular pupil."""
    fc = 2 * na / (wl_um * 1e-3)                     # cut-off in lp/mm
    v = np.clip(np.asarray(f_lpmm, float) / fc, 0, 1)
    return (2 / np.pi) * (np.arccos(v) - v * np.sqrt(1 - v ** 2))


def radial_otf(na, defocus_um, wl_um=WAVELENGTH_UM, n=512, r_pupil=100):
    """OTF(f) for a circular pupil with defocus. Returns (f in lp/mm, OTF)."""
    y, x = np.mgrid[-n // 2:n // 2, -n // 2:n // 2]
    rho = np.hypot(x, y) / r_pupil                  # 1 at the pupil edge
    # defocus wavefront W = dz * NA^2 * rho^2 / 2 (paraxial)
    w_um = defocus_um * na ** 2 * rho ** 2 / 2
    pupil = (rho <= 1) * np.exp(2j * np.pi * w_um / wl_um)
    psf = np.abs(np.fft.fft2(np.fft.ifftshift(pupil))) ** 2
    otf = np.fft.fftshift(np.fft.ifft2(psf))
    otf = np.real(otf) / np.real(otf[n // 2, n // 2])
    prof = otf[n // 2, n // 2:]                      # along one axis, radially symmetric
    # pupil radius r_pupil samples = NA / wl, so the cut-off (2 NA / wl) sits at 2 r_pupil
    f = np.arange(prof.size) / r_pupil * (na / (wl_um * 1e-3))
    return f, prof


def otf_at(f_lpmm, na, defocus_um):
    f, prof = radial_otf(na, defocus_um)
    return np.interp(f_lpmm, f, prof, right=0.0)


def blur(img, px_um, na, defocus_um):
    """Apply the imager OTF to an image sampled at px_um (object space)."""
    h, w = img.shape[:2]
    fy = np.fft.fftfreq(h, d=px_um * 1e-3)
    fx = np.fft.fftfreq(w, d=px_um * 1e-3)
    fr = np.hypot(*np.meshgrid(fx, fy))
    f, prof = radial_otf(na, defocus_um)
    otf = np.interp(fr, f, prof, right=0.0)
    if img.ndim == 2:
        return np.real(np.fft.ifft2(np.fft.fft2(img) * otf))
    return np.stack([np.real(np.fft.ifft2(np.fft.fft2(img[..., c]) * otf))
                     for c in range(img.shape[2])], axis=-1)


def add_noise(img, photons, read_e=3.0, rng=None):
    """Poisson-Gaussian noise; photons = electrons per pixel at full transmission."""
    rng = rng or np.random.default_rng()
    e = rng.poisson(np.clip(img, 0, None) * photons).astype(float)
    e += rng.normal(0, read_e, img.shape)
    return np.clip(e / photons, 0, 1)


def to_classifier(img, out_px=300):
    """Resample a square crop to the classifier input size (area averaging)."""
    s = out_px / img.shape[0]
    z = (s, s) if img.ndim == 2 else (s, s, 1)
    return np.clip(zoom(img, z, order=1, prefilter=False), 0, 1)


def degrade(crop, px_um, na=None, defocus_um=0.0, photons=None, out_px=300, rng=None):
    """Full chain: optics at source sampling, resample to 300 px, sensor noise."""
    img = crop
    if na is not None:
        img = np.clip(blur(img, px_um, na, defocus_um), 0, 1)
    img = to_classifier(img, out_px)
    if photons is not None:
        img = add_noise(img, photons, rng=rng)
    return img


# degradation levels: one parameter varied at a time around the Week 2 design point
LEVELS = (
    [dict(name="clean")] +
    [dict(name=f"na_{na:.3f}", na=na) for na in (0.12, 0.06, 0.045, 0.03, 0.02, 0.015, 0.01)] +
    [dict(name=f"defocus_{dz:03d}um", na=0.06, defocus_um=dz) for dz in (50, 100, 200, 400)] +
    [dict(name=f"photons_{p}", photons=p) for p in (1000, 300, 100, 30, 10)]
)


def level_mtf(level):
    """System MTF of a level at the classifier Nyquist frequency (89.8 lp/mm)."""
    if level.get("na") is None:
        return 1.0
    return float(otf_at(F_NYQUIST_LPMM, level["na"], level.get("defocus_um", 0.0)))


if __name__ == "__main__":
    print(f"closed form MTF at {F_NYQUIST_LPMM} lp/mm, NA 0.06: {mtf_diffraction(F_NYQUIST_LPMM, 0.06):.3f}")
    print(f"numerical OTF, same point:            {otf_at(F_NYQUIST_LPMM, 0.06, 0):.3f}")
    for lv in LEVELS:
        print(f"{lv['name']:16s} MTF(f_N) = {level_mtf(lv):6.3f}")
