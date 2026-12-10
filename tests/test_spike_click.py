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


if __name__ == "__main__":
    unittest.main()
