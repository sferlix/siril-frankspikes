"""Non-stellar rejection (galaxies, nebula, duplicate detections) and the
FITS focal-length recovery / row-order / header round trip - see
filter_nonstellar, measure_source_shape, find_focal_length, _load_fits and
_save_fits."""
import os
import tempfile
import unittest
import numpy as np
from _harness import fs

H, W = 300, 300


def _canvas(bg=0.15):
    return np.full((H, W), bg, dtype=np.float64)


def _gauss(img, cx, cy, sigma, amp, ratio=1.0, angle=0.0):
    yy, xx = np.mgrid[0:H, 0:W]
    c, s = np.cos(angle), np.sin(angle)
    u = (xx - cx) * c + (yy - cy) * s
    v = -(xx - cx) * s + (yy - cy) * c
    img += amp * np.exp(-(u ** 2 / (2 * (sigma * ratio) ** 2) + v ** 2 / (2 * sigma ** 2)))


def _rgb(img):
    img = np.clip(img, 0.0, 1.0)
    return np.stack([img, img, img], axis=-1).astype(np.float32)


def _field(img, n=30, seed=4):
    """A sprinkling of small, round, faint stars, so the field-relative
    statistics (elongation p90, median fwhm) have something to work with."""
    rng = np.random.default_rng(seed)
    stars = []
    while len(stars) < n:
        x, y = rng.uniform(15, W - 15), rng.uniform(15, H - 15)
        if np.hypot(x - 150, y - 150) < 60:     # keep the test object's area clear
            continue
        if any(np.hypot(x - sx, y - sy) < 12 for sx, sy, _f, _a in stars):
            continue                             # and no accidental doubles
        _gauss(img, x, y, 1.3, 0.35)
        stars.append((x, y, 3.0, 0.35))
    return stars


def _kept_near(kept, x, y, r=4.0):
    return [s for s in kept if np.hypot(s[0] - x, s[1] - y) < r]


class TestFilterNonstellar(unittest.TestCase):
    def test_round_saturated_star_kept_and_its_duplicates_merged(self):
        img = _canvas()
        field = _field(img)
        _gauss(img, 150, 150, 6.0, 2.0)            # clipped flat top
        dets = [(150, 150, 14.0, 0.85), (147, 151, 9.0, 0.85), (153, 148, 8.0, 0.85)]
        kept, stats = fs.filter_nonstellar(_rgb(img), field + dets)
        self.assertEqual(len(_kept_near(kept, 150, 150, 6.0)), 1)
        self.assertGreaterEqual(stats["merged"], 2)

    def test_oversized_findstar_fit_on_nebula_rejected_star_inside_kept(self):
        """Siril's findstar can fit a FWHM of hundreds of px over a bright
        nebula patch (Strega_v3: 300-1000px) - a spike that long is absurd.
        The small star the measurement finds inside that patch keeps its own
        detection (the bogus one must not claim/merge it)."""
        img = _canvas()
        field = _field(img)
        _gauss(img, 150, 150, 60.0, 0.3)            # broad nebula glow
        _gauss(img, 158, 146, 1.4, 0.5)             # a small star on it
        _gauss(img, 40, 40, 3.0, 2.0)               # a clipped star sets the clip level
        field.append((40, 40, 8.0, 0.85))
        dets = [(150, 150, 480.0, 0.3), (158, 146, 3.3, 0.5)]
        kept, stats = fs.filter_nonstellar(_rgb(img), field + dets)
        self.assertEqual(stats["oversized"], 1)
        self.assertFalse(any(s[2] > 100 for s in kept))
        near = _kept_near(kept, 158, 146, 3.0)
        self.assertEqual(len(near), 1)
        self.assertAlmostEqual(near[0][2], 3.3)

    def test_big_soft_bright_star_kept_with_its_visible_size(self):
        """A bright star after stretching/star reduction: a big soft disc
        peaking just under white, round, with a steep edge (Strega_v7b) -
        not a round galaxy, despite being big and unclipped. Its size is
        what is seen, not the detector's (smaller) FWHM."""
        img = _canvas()
        field = _field(img)
        yy, xx = np.mgrid[0:H, 0:W]
        img += 0.8 * np.exp(-((np.hypot(xx - 150, yy - 150) / 13.0) ** 4))   # peak 0.95
        _gauss(img, 40, 40, 3.0, 2.0)               # a clipped star sets the clip level
        field.append((40, 40, 8.0, 0.85))
        kept, stats = fs.filter_nonstellar(_rgb(img), field + [(150, 150, 18.0, 0.8)])
        near = _kept_near(kept, 150, 150, 3.0)
        self.assertEqual(len(near), 1)
        self.assertGreater(near[0][2], 20.0)        # ~23px visible diameter, not 18
        self.assertEqual(stats["unsaturated"], 0)

    def test_bright_star_in_a_wide_soft_halo_is_kept(self):
        """Strega_v10c's yellow star: a compact, nearly white (unclipped)
        core a bit past the size limit, inside a broad soft glow that fails
        the steep-edge test - still a star, not a round galaxy."""
        img = _canvas()
        field = _field(img)
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.hypot(xx - 150, yy - 150)
        # core ~13px (just past the ~12px limit), peak 0.97, wide glow
        img += 0.52 * np.exp(-((r / 9.0) ** 8)) + 0.3 * np.exp(-(r / 18.0) ** 2)
        _gauss(img, 40, 40, 3.0, 2.0)               # a clipped star sets the clip level
        field.append((40, 40, 8.0, 0.85))
        kept, stats = fs.filter_nonstellar(_rgb(img), field + [(150, 150, 18.0, 0.8)])
        self.assertEqual(len(_kept_near(kept, 150, 150, 3.0)), 1)

    def test_saturated_star_gets_its_visible_size(self):
        img = _canvas()
        field = _field(img)
        _gauss(img, 150, 150, 5.0, 3.0)             # clipped: half-max disc ~19px across
        kept, _stats = fs.filter_nonstellar(_rgb(img), field + [(150, 150, 9.0, 0.85)])
        near = _kept_near(kept, 150, 150, 3.0)
        self.assertEqual(len(near), 1)
        self.assertGreater(near[0][2], 15.0)

    def test_soft_star_supplement_finds_a_wide_soft_star_not_a_clump(self):
        img = _canvas(0.4)
        field = _field(img)
        yy, xx = np.mgrid[0:H, 0:W]
        # a stretched star's profile: steeper-edged than a Gaussian, FWHM ~10px
        img += 0.45 * np.exp(-((np.hypot(xx - 150, yy - 150) / 5.65) ** 3))
        _gauss(img, 230, 230, 6.0, 0.45, ratio=3.0, angle=0.7)                        # elongated clump
        found = fs.detect_soft_bright_stars(_rgb(img), field)
        self.assertEqual(len(_kept_near(found, 150, 150, 4.0)), 1)
        self.assertEqual(_kept_near(found, 230, 230, 15.0), [])
        self.assertEqual(fs.detect_soft_bright_stars(_rgb(img), []), [])

    def test_soft_star_supplement_finds_a_haloed_star(self):
        """Strega_v10c: a nearly white compact core in a wide soft glow,
        which findstar didn't report - the steep-edge test fails on the
        glow, the white compact core still marks it as a star."""
        img = _canvas(0.15)
        field = _field(img)
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.hypot(xx - 150, yy - 150)
        img += 0.6 * np.exp(-((r / 3.5) ** 2)) + 0.3 * np.exp(-(r / 12.0) ** 2)
        _gauss(img, 40, 40, 3.0, 2.0)               # sets the clip level near 1
        found = fs.detect_soft_bright_stars(_rgb(img), field)
        self.assertEqual(len(_kept_near(found, 150, 150, 4.0)), 1)

    def test_elongated_galaxy_rejected_with_all_its_detections(self):
        img = _canvas()
        field = _field(img)
        _gauss(img, 150, 150, 4.0, 1.5, ratio=3.5, angle=0.5)
        dets = [(150, 150, 20.0, 0.8), (160, 155, 12.0, 0.8), (140, 145, 6.0, 0.8)]
        kept, stats = fs.filter_nonstellar(_rgb(img), field + dets)
        self.assertEqual(_kept_near(kept, 150, 150, 20.0), [])
        self.assertGreaterEqual(stats["elongated"], 1)
        self.assertEqual(len(kept), len(field))

    def test_big_unsaturated_round_blob_rejected(self):
        """A face-on galaxy: round, but far bigger than any star and not
        clipped - only a saturated star can look that big."""
        img = _canvas()
        field = _field(img)
        _gauss(img, 150, 150, 14.0, 0.7)
        _gauss(img, 40, 40, 3.0, 2.0)               # a clipped star sets the clip level
        field.append((40, 40, 8.0, 0.85))
        kept, stats = fs.filter_nonstellar(_rgb(img), field + [(150, 150, 30.0, 0.7)])
        self.assertEqual(_kept_near(kept, 150, 150, 10.0), [])
        self.assertEqual(stats["unsaturated"], 1)

    def test_extended_nebula_crest_rejected(self):
        img = _canvas()
        field = _field(img, n=20)
        yy, xx = np.mgrid[0:H, 0:W]
        img += 0.75 * np.clip(1.0 - np.abs(yy - 0.5 * xx - 60) / 40.0, 0, 1)   # broad ridge
        kept, stats = fs.filter_nonstellar(_rgb(img), field + [(150, 135, 25.0, 0.7)])
        self.assertEqual(_kept_near(kept, 150, 135, 10.0), [])
        self.assertGreaterEqual(stats["extended"], 1)

    def test_star_inside_nebula_survives_the_nebula_being_rejected(self):
        """An extended blob only claims its bright core for merging - a
        real star elsewhere inside the same nebula keeps its own spike."""
        img = _canvas()
        yy, xx = np.mgrid[0:H, 0:W]
        img += 0.5 * np.exp(-((xx - 150) ** 2 + (yy - 150) ** 2) / (2 * 70.0 ** 2))
        field = _field(img)
        _gauss(img, 190, 160, 3.0, 2.0)            # clipped star on the nebula
        dets = [(150, 150, 30.0, 0.5), (190, 160, 7.0, 0.9)]
        kept, _stats = fs.filter_nonstellar(_rgb(img), field + dets)
        self.assertEqual(len(_kept_near(kept, 190, 160, 4.0)), 1)

    def test_close_double_star_keeps_both_members(self):
        img = _canvas()
        field = _field(img)
        _gauss(img, 145, 150, 2.2, 2.0)
        _gauss(img, 155, 150, 2.2, 2.0)
        dets = [(145, 150, 6.0, 0.85), (155, 150, 6.0, 0.85)]
        kept, _stats = fs.filter_nonstellar(_rgb(img), field + dets)
        self.assertEqual(len(_kept_near(kept, 145, 150, 3.0)), 1)
        self.assertEqual(len(_kept_near(kept, 155, 150, 3.0)), 1)

    def test_small_round_stars_untouched(self):
        img = _canvas()
        field = _field(img)
        kept, stats = fs.filter_nonstellar(_rgb(img), field)
        self.assertEqual(len(kept), len(field))
        self.assertEqual(stats["elongated"] + stats["extended"] + stats["unsaturated"], 0)

    def test_empty_input(self):
        kept, _stats = fs.filter_nonstellar(_rgb(_canvas()), [])
        self.assertEqual(kept, [])

    def test_extra_tuple_fields_are_preserved(self):
        img = _canvas()
        field = [s + ("extra",) for s in _field(img)]
        kept, _stats = fs.filter_nonstellar(_rgb(img), field)
        self.assertTrue(all(len(s) == 5 and s[4] == "extra" for s in kept))


class TestFocalLengthRecovery(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def _write(self, name, **keys):
        from astropy.io import fits
        hdu = fits.PrimaryHDU(data=np.zeros((3, 8, 8), dtype=np.float32))
        for k, v in keys.items():
            hdu.header[k] = v
        path = os.path.join(self.tmpdir, name)
        hdu.writeto(path, overwrite=True)
        return path

    def test_own_focallen_wins(self):
        p = self._write("a.fit", FOCALLEN=750.0)
        self._write("b.fit", FOCALLEN=300.0)
        self.assertEqual(fs.find_focal_length(p), (750.0, "declared"))

    def test_plate_scale_and_pixel_size(self):
        # 3.76um pixels at 1.5345"/px -> ~505mm
        p = self._write("solved.fit", XPIXSZ=3.76, CDELT1=-0.000426254, CDELT2=0.000426254)
        fl, src = fs.find_focal_length(p)
        self.assertAlmostEqual(fl, 505.4, delta=1.0)
        self.assertIn("plate scale", src)

    def test_cd_matrix_plate_scale(self):
        p = self._write("cd.fit", XPIXSZ=3.76, CD1_1=-0.000426254, CD2_1=0.0)
        self.assertAlmostEqual(fs.find_focal_length(p)[0], 505.4, delta=1.0)

    def test_siblings_that_agree_are_used(self):
        p = self._write("final.fit")
        self._write("stack.fit", FOCALLEN=505.0)
        self._write("starless.fit", FOCALLEN=505.3)
        fl, src = fs.find_focal_length(p)
        self.assertAlmostEqual(fl, 505.15, places=2)
        self.assertIn("same folder", src)

    def test_siblings_that_disagree_are_ignored(self):
        p = self._write("final.fit")
        self._write("refractor.fit", FOCALLEN=300.0)
        self._write("sct.fit", FOCALLEN=2000.0)
        self.assertEqual(fs.find_focal_length(p), (None, None))

    def test_non_fits_image_uses_neighbouring_fits(self):
        self._write("stack.fit", FOCALLEN=420.0)
        jpg = os.path.join(self.tmpdir, "export.jpg")
        open(jpg, "wb").close()
        self.assertEqual(fs.find_focal_length(jpg)[0], 420.0)

    def test_nothing_anywhere(self):
        p = self._write("lonely.fit")
        self.assertEqual(fs.find_focal_length(p), (None, None))


class TestFitsRowOrderAndHeader(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def test_top_down_file_is_flipped_to_raw_order(self):
        from astropy.io import fits
        data = np.zeros((3, 4, 5), dtype=np.float32)
        data[:, 0, :] = 1.0                       # stored row 0 = TOP for this file
        hdu = fits.PrimaryHDU(data=data)
        hdu.header["ROWORDER"] = "TOP-DOWN"
        path = os.path.join(self.tmpdir, "td.fit")
        hdu.writeto(path)
        raw = fs._load_fits(path)                 # raw contract: row 0 = bottom
        self.assertTrue(np.all(raw[-1] == 1.0))
        self.assertTrue(np.all(raw[0] == 0.0))

    def test_save_keeps_source_keywords(self):
        from astropy.io import fits
        hdu = fits.PrimaryHDU(data=np.zeros((3, 4, 5), dtype=np.float32))
        hdu.header["FOCALLEN"] = 505.0
        hdu.header["XPIXSZ"] = 3.76
        hdu.header["ROWORDER"] = "TOP-DOWN"
        hdu.header.add_history("earlier step")
        src = os.path.join(self.tmpdir, "src.fit")
        hdu.writeto(src)
        rgb, header = fs._load_fits(src, return_header=True)
        out = os.path.join(self.tmpdir, "out.fit")
        fs._save_fits(out, rgb[::-1], 32, header=header)
        h2 = fits.getheader(out)
        self.assertEqual(h2["FOCALLEN"], 505.0)
        self.assertEqual(h2["XPIXSZ"], 3.76)
        self.assertNotIn("ROWORDER", h2)          # written in standard bottom-up order
        self.assertIn("earlier step", str(h2.get("HISTORY")))
        np.testing.assert_allclose(fs._load_fits(out), rgb, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
