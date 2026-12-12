"""Sharpness above 100, the diffraction rainbow the Wand sets, and manual
Ctrl+Click spikes snapping to the clicked star's centre."""
import unittest
import numpy as np
from _harness import fs


def _star_img(cx, cy, sigma=3.0, amp=0.8, bg=0.1, size=200, noise=0.005, seed=1):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    img = bg + amp * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma ** 2))
    img = img + rng.normal(0, noise, img.shape)
    return np.repeat(np.clip(img, 0, 1)[..., None], 3, axis=2).astype(np.float32)


class TestSnapToStar(unittest.TestCase):
    def test_click_off_centre_snaps_to_the_star(self):
        img = _star_img(100.3, 80.7)
        for dx, dy in ((0, 0), (5, -4), (-7, 6)):
            x, y, fwhm = fs.snap_to_star(img, 100 + dx, 81 + dy, 12)
            self.assertAlmostEqual(x, 100.3, delta=0.5)
            self.assertAlmostEqual(y, 80.7, delta=0.5)
            self.assertGreater(fwhm, 5.0)

    def test_saturated_star_snaps_to_its_plateau_centre(self):
        img = _star_img(60.5, 120.5, sigma=5.0, amp=3.0)
        x, y, _f = fs.snap_to_star(img, 66, 115, 12)
        self.assertAlmostEqual(x, 60.5, delta=0.6)
        self.assertAlmostEqual(y, 120.5, delta=0.6)

    def test_empty_sky_keeps_the_click(self):
        img = _star_img(30, 30, amp=0.0)
        self.assertIsNone(fs.snap_to_star(img, 120, 120, 12))


class TestSharpnessAbove100(unittest.TestCase):
    def _layer(self, sharp):
        cfg = dict(fs.SPIKE_DEFAULTS)
        cfg["sharpness"] = sharp
        stars = [(100.0, 100.0, 12.0, 1.0, (1.0, 1.0, 1.0), True, None)]
        return fs.render_spike_layer((200, 200), 0, 0, 200, 200, stars, cfg)

    def test_slider_reaches_past_100(self):
        self.assertGreater(fs.SPIKE_SHARPNESS_MAX, 100.0)

    def test_higher_sharpness_gives_crisper_edges(self):
        def crispness(layer):
            # edge contrast relative to brightness: mean |gradient| / mean
            lum = layer.mean(axis=2).astype(np.float64)
            gy, gx = np.gradient(lum)
            return float(np.hypot(gx, gy).mean() / max(lum.mean(), 1e-9))
        soft, base, crisp = self._layer(50.0), self._layer(100.0), self._layer(200.0)
        self.assertLess(crispness(soft), crispness(base))
        self.assertGreater(crispness(crisp), crispness(base) * 1.1)
        self.assertLessEqual(crisp.max(), 1.0)
        self.assertGreaterEqual(crisp.min(), 0.0)


class TestWandRainbow(unittest.TestCase):
    def test_rainbow_is_visible_and_spaced_to_the_spike_length(self):
        stars = [(float(i), 0.0, f, 1.0) for i, f in enumerate(np.linspace(2, 30, 400))]
        g, anchors, _simple, _info = fs.magic_wand_spikes(500.0, stars, 30.0)
        self.assertGreaterEqual(anchors[1]["rainbow"], 50.0)
        p = g["rainbow_period"]
        self.assertTrue(fs.WAND_RAINBOW_PERIOD_MIN <= p <= fs.WAND_RAINBOW_PERIOD_MAX)
        # a Medium star's spike shows at least two segments
        self.assertGreaterEqual(anchors[1]["diam"] * anchors[1]["length"] / p, 2.0)

    def test_long_spike_keeps_its_colours_out_along_it(self):
        """A big star's long spike must not go white past a short coloured
        stretch near the star: its segments widen with its length."""
        def chroma_far(fwhm):
            cfg = dict(fs.SPIKE_DEFAULTS)
            cfg.update(rays=4, rotation=0.0, variation=0.0, twinkle=0.0, rainbow_period=20.0)
            cfg["anchors"] = [dict(fs.SPIKE_DEFAULTS["anchors"][1], diam=2.0, length=6.0,
                                   intensity=100.0, rainbow=90.0, saturation=90.0,
                                   soft_flare=0.0, ring_flare=0.0, flare_rays=0.0)]
            star = [(20.0, 300.0, fwhm, 1.0, (1.0, 1.0, 1.0), True, None)]
            lay = fs.render_spike_layer((600, 600), 0, 0, 600, 600, star, cfg)
            L = fwhm * 6.0
            seg = lay[300, int(20 + 0.5 * L):int(20 + 0.8 * L)]
            return float((seg.max(axis=1) - seg.min(axis=1)).max() / max(seg.max(), 1e-6))
        self.assertGreater(chroma_far(80.0), 0.6 * chroma_far(10.0))

    def test_rainbow_segments_are_coloured(self):
        d = np.linspace(0, 100, 101).astype(np.float32)
        r, g, b = fs._diffraction_mult(d, 25.0, 60.0, 65.0)
        spread = np.max(np.stack([r, g, b]), axis=0) - np.min(np.stack([r, g, b]), axis=0)
        self.assertGreater(float(spread.max()), 0.3)


if __name__ == "__main__":
    unittest.main()


class TestSmallStarRainbow(unittest.TestCase):
    """With a wide Rainbow segment spacing (the user had 83px) a small
    star's short spike showed only the near-white first segment; its
    colours must read about as strongly as a big star's."""

    def _chroma(self, fwhm, period):
        base = dict(fs.SPIKE_DEFAULTS["anchors"][1], soft_flare=0.0, ring_flare=0.0,
                    length=7.0, intensity=125.0, thickness=0.9, rainbow=60.0, saturation=60.0)
        cfg = {"anchors": [dict(base, diam=8.0), dict(base, diam=40.0)], "rays": 4,
               "rotation": 0.0, "variation": 0.0, "twinkle": 0.0, "hue": 0.0,
               "sharpness": 100.0, "rainbow_period": period}
        W = 700
        layer = fs.render_spike_layer((W, W), 0, 0, W, W,
                                      [(350.0, 350.0, fwhm, 1.0, (1, 1, 1), False, None)], cfg)
        row = layer[349:352, 350:, :].max(axis=0)
        seg = row[int(fwhm * 1.5):int(fwhm * 7)]
        return float((seg.max(axis=1) - seg.min(axis=1)).mean())

    def test_small_star_keeps_its_colours_with_a_wide_spacing(self):
        small, big = self._chroma(9.0, 83.0), self._chroma(30.0, 83.0)
        self.assertGreater(small, 0.7 * big)


class TestSimpleModeColourAtEverySize(unittest.TestCase):
    """Simple mode: rainbow and colour saturation stay as set for small
    stars too (they used to fade to 0 at the minimum diameter with the
    spike's strength, so only big stars showed the rainbow)."""

    def test_small_star_gets_the_set_rainbow_and_saturation(self):
        import tkinter as tk
        from test_app_smoke import make_app
        try:
            root, app = make_app()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        try:
            app.spike_mode.set("uniform")
            app.spike_uniform_min_diam.set(7.0)
            app.spike_uniform["rainbow"].set(100.0)
            app.spike_uniform["saturation"].set(65.0)
            anchors = sorted(app._uniform_anchors(), key=lambda a: a["diam"])
            p = fs._interp_anchor_params(anchors, 10.0)
            self.assertAlmostEqual(p["rainbow"], 100.0, places=3)
            self.assertAlmostEqual(p["saturation"], 65.0, places=3)
            self.assertLess(p["intensity"], app.spike_uniform["intensity"].get())
        finally:
            root.destroy()
