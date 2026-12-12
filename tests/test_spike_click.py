"""Ctrl+Click on a spike ray (not just on the star) removes that star's
spike - see spike_ray_hit and App._find_spike_ray_at."""
import unittest
from unittest import mock
import numpy as np
from _harness import fs
from test_app_smoke import AppCase


def _cfg(rotation=0.0, rays=4, length=5.0):
    anchors = [dict(fs.SPIKE_DEFAULTS["anchors"][1], diam=2.0, length=length, intensity=100.0)]
    return {"anchors": anchors, "rays": rays, "rotation": rotation, "variation": 0.0, "twinkle": 0.0}


def _star(x, y, fwhm=10.0):
    return (x, y, fwhm, 1.0, (1.0, 1.0, 1.0), False, None)


class TestSpikeRayHit(unittest.TestCase):
    def test_click_along_a_ray_finds_its_star(self):
        stars = [_star(100, 100)]                     # rays 50px long at 0/90/180/270 deg
        self.assertEqual(fs.spike_ray_hit(stars, _cfg(), 140, 101, 2.0), 0)
        self.assertEqual(fs.spike_ray_hit(stars, _cfg(), 100, 60, 2.0), 0)

    def test_between_rays_or_past_the_tip_misses(self):
        stars = [_star(100, 100)]
        self.assertIsNone(fs.spike_ray_hit(stars, _cfg(), 130, 130, 2.0))   # diagonal
        self.assertIsNone(fs.spike_ray_hit(stars, _cfg(), 160, 100, 2.0))   # beyond 50px

    def test_follows_rotation(self):
        stars = [_star(100, 100)]
        self.assertEqual(fs.spike_ray_hit(stars, _cfg(rotation=45.0), 128, 128, 2.0), 0)
        self.assertIsNone(fs.spike_ray_hit(stars, _cfg(rotation=45.0), 140, 100, 2.0))

    def test_nearest_ray_wins(self):
        stars = [_star(100, 100), _star(100, 104)]
        self.assertEqual(fs.spike_ray_hit(stars, _cfg(), 130, 103.5, 3.0), 1)

    def test_star_below_cutoff_has_no_ray(self):
        stars = [(100, 100, 1.0, 1.0, (1, 1, 1), False, None)]   # fwhm < diam 2, no twinkle
        self.assertIsNone(fs.spike_ray_hit(stars, _cfg(), 103, 100, 2.0))


class TestCtrlClickOnSpike(AppCase):
    def test_ctrl_click_on_a_ray_disables_that_star(self):
        a = self.app
        a.loaded = True
        a.full_shape = (400, 400)
        a._stars = [(200.0, 200.0, 20.0, 1.0, (1.0, 1.0, 1.0))]
        a.spike_enabled.set(True)
        a._schedule_spike_preview = lambda: None
        cfg = _cfg(length=5.0)                         # ray reaches 100px
        ident = lambda sx, sy: (float(sx), float(sy))  # screen px == full-res px
        with mock.patch.object(a, "_spike_config", return_value=cfg), \
                mock.patch.object(a, "_canvas_to_full", side_effect=ident):
            a._on_canvas_ctrl_click(mock.Mock(x=270, y=200))   # 70px out along a ray
        self.assertIn(0, a._spike_disabled)
        self.assertEqual(a._spike_manual, [])

    def test_ctrl_click_on_empty_sky_still_adds_a_manual_spike(self):
        a = self.app
        a.loaded = True
        a.full_shape = (400, 400)
        a._stars = [(200.0, 200.0, 20.0, 1.0, (1.0, 1.0, 1.0))]
        a.spike_enabled.set(True)
        a._schedule_spike_preview = lambda: None
        ident = lambda sx, sy: (float(sx), float(sy))
        with mock.patch.object(a, "_spike_config", return_value=_cfg()), \
                mock.patch.object(a, "_canvas_to_full", side_effect=ident):
            a._on_canvas_ctrl_click(mock.Mock(x=260, y=260))   # diagonal: between rays
        self.assertEqual(a._spike_disabled, set())
        self.assertEqual(len(a._spike_manual), 1)


class TestCtrlClickSnap(AppCase):
    def _setup(self, stars):
        a = self.app
        a.loaded = True
        a.full_shape = (300, 300)
        yy, xx = np.mgrid[0:300, 0:300]
        img = 0.1 + 0.8 * np.exp(-((xx - 150.4) ** 2 + (yy - 120.6) ** 2) / (2 * 3.0 ** 2))
        a._pristine_full = np.repeat(img[..., None], 3, axis=2).astype(np.float32)
        a._stars = stars
        a.zoom_pct = 1.0
        a.spike_enabled.set(True)
        a._schedule_spike_preview = lambda: None
        return a

    def _click(self, a, x, y):
        ident = lambda sx, sy: (float(sx), float(sy))
        with mock.patch.object(a, "_spike_config", return_value=_cfg()), \
                mock.patch.object(a, "_canvas_to_full", side_effect=ident):
            a._on_canvas_ctrl_click(mock.Mock(x=x, y=y))

    def test_manual_spike_lands_on_the_star_centre_not_the_click(self):
        a = self._setup([])
        self._click(a, 157, 114)                      # 7px off, diagonally
        self.assertEqual(len(a._spike_manual), 1)
        _id, x, y, _f, _a, _c = a._spike_manual[0]
        self.assertAlmostEqual(x, 150.4, delta=0.5)
        self.assertAlmostEqual(y, 120.6, delta=0.5)

    def test_snapping_onto_a_listed_star_toggles_it_instead_of_stacking(self):
        a = self._setup([(150.4, 120.6, 1.5, 1.0, (1.0, 1.0, 1.0))])   # below the cutoff (2.0)
        self._click(a, 161, 110)                      # outside the 10px hit radius
        self.assertEqual(a._spike_manual, [])
        self.assertIn(0, a._spike_forced)

    def test_a_faint_listed_neighbour_does_not_steal_the_click(self):
        """Dense field: a faint listed star 6px from the bright unlisted
        star clicked on - the click must add the bright star's spike, not
        toggle the faint neighbour (which showed nothing)."""
        faint = (155.0, 125.0, 1.5, 0.01, (1.0, 1.0, 1.0))
        a = self._setup([faint])
        self._click(a, 152, 122)
        self.assertNotIn(0, a._spike_forced)
        self.assertNotIn(0, a._spike_disabled)
        self.assertEqual(len(a._spike_manual), 1)
        _id, x, y, _f, _a, _c = a._spike_manual[0]
        self.assertAlmostEqual(x, 150.4, delta=0.5)
        self.assertAlmostEqual(y, 120.6, delta=0.5)


class TestHandGivenSpikeLooksLikeTheOthers(unittest.TestCase):
    """A spike the user adds by hand (forced or manual) on a star smaller
    than the cutoff must look like a regular spike - not a stub scaled to
    the tiny star, and in Simple mode not the zero-effect start of the
    ramp (both made Ctrl+Click spikes invisible)."""

    def _layer(self, anchors, fwhm, forced=True, hand_look=None, override=None):
        cfg = {"anchors": anchors, "rays": 4, "rotation": 0.0, "variation": 0.0,
               "twinkle": 0.0, "hue": 0.0, "sharpness": 100.0, "hand_look": hand_look}
        stars = [(100.0, 100.0, fwhm, 1.0, (1.0, 1.0, 1.0), forced, override)]
        return fs.render_spike_layer((200, 200), 0, 0, 200, 200, stars, cfg)

    def _reach(self, layer):
        row = layer[100, 100:, :].max(axis=1)
        lit = np.nonzero(row > 0.05)[0]
        return int(lit.max()) if lit.size else 0

    def test_per_size_forced_small_star_matches_the_smallest_regular_spike(self):
        base = dict(fs.SPIKE_DEFAULTS["anchors"][1], soft_flare=0.0, ring_flare=0.0)
        anchors = [dict(base, diam=10.0, length=3.0, intensity=100.0),
                   dict(base, diam=30.0, length=4.0, intensity=120.0)]
        forced = self._layer(anchors, 3.0)
        regular = self._layer(anchors, 10.0, forced=False)
        self.assertGreater(self._reach(forced), 20)
        self.assertAlmostEqual(self._reach(forced), self._reach(regular), delta=2)

    def test_simple_mode_forced_star_is_visible(self):
        base = dict(fs.SPIKE_DEFAULTS["anchors"][1], soft_flare=0.0, ring_flare=0.0)
        full = dict(base, length=4.0, intensity=120.0)
        zero = dict(full, intensity=0.0, rainbow=0.0)
        anchors = [dict(zero, diam=8.0), dict(full, diam=32.0)]
        layer = self._layer(anchors, 4.0, hand_look=full)
        self.assertGreater(self._reach(layer), 20)
        self.assertGreater(float(layer.max()), 0.3)
        # exactly the slider values, as if the user had set them on the star
        same = self._layer(anchors, 4.0, override=full)
        self.assertTrue(np.allclose(layer, same))


if __name__ == "__main__":
    unittest.main()
