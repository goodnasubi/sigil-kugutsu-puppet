import unittest

from kugutsu.silhouette import State, compare, compare_view


def rectangle(dx=0, dy=0):
    return [[int(2 <= x - dx <= 7 and 1 <= y - dy <= 4)
             for x in range(20)] for y in range(10)]


class SilhouetteTest(unittest.TestCase):
    def setUp(self):
        self.spec = {"cameras": [], "silhouette": [], "assets": []}
        self.refs, self.actual = {}, {}
        for view in ("front", "diagonal", "left"):
            ref = view + ".png"
            self.spec["assets"].append(dict(id=ref))
            self.spec["cameras"].append(dict(
                id="cam_" + view, position_m=[3, 6, 2], look_at=[0, 2, 2],
                fov_deg=90, width_px=20, height_px=10, fov_axis="horizontal"))
            self.spec["silhouette"].append(dict(
                view=view, camera="cam_" + view, reference=ref,
                reference_kind="render", tol_m=2.5))
            self.refs[ref] = rectangle()
            self.actual[view] = rectangle()
        self.camera = self.spec["cameras"][0]
        self.front = self.spec["silhouette"][0]

    def overall(self):
        return compare(self.spec, self.refs, self.actual)

    def deviation(self):
        return compare_view(self.spec, "front", self.refs, self.actual).deviation_m

    def test_translation_and_axis(self):
        self.assertEqual(self.deviation(), 0)
        self.assertEqual(self.overall(), State.PASS)
        # 距離5 m、水平画角90度で幅10 m。移動量は5 px。
        self.actual["front"] = rectangle(3, 4)
        self.assertAlmostEqual(self.deviation(), 2.5)
        self.assertEqual(self.overall(), State.PASS)
        self.camera["fov_axis"] = "vertical"
        self.assertAlmostEqual(self.deviation(), 5)
        self.assertEqual(self.overall(), State.FAIL)

    def test_extra_component_in_either_direction(self):
        extra = rectangle()
        extra[4][17] = 1
        self.actual["front"] = extra
        self.assertAlmostEqual(self.deviation(), 5)
        self.refs["front.png"], self.actual["front"] = extra, rectangle()
        self.assertAlmostEqual(self.deviation(), 5)

    def test_hole_generates_inner_contour(self):
        full = [[1] * 20 for _ in range(10)]
        self.refs["front.png"] = full
        self.actual["front"] = [row[:] for row in full]
        self.actual["front"][5][10] = 0
        self.assertAlmostEqual(self.deviation(), 2)

    def test_missing_declarations(self):
        for row, key in [(self.camera, k) for k in self.camera] + [
                (self.front, "tol_m"), (self.front, "reference_kind")]:
            with self.subTest(key=key):
                value = row.pop(key)
                self.assertEqual(self.overall(), State.UNVERIFIED)
                row[key] = value
        self.front["reference_kind"] = "sheet"
        self.assertEqual(self.overall(), State.UNVERIFIED)

    def test_three_views(self):
        self.spec["silhouette"].pop()
        self.assertEqual(self.overall(), State.UNVERIFIED)
        self.actual["diagonal"] = rectangle(6)
        self.assertEqual(self.overall(), State.FAIL)

    def test_unusable_masks(self):
        for mask in (None, [[0] * 20 for _ in range(10)], [[1]], [[2] * 20 for _ in range(10)]):
            self.actual["left"] = mask
            self.assertEqual(self.overall(), State.UNVERIFIED)
