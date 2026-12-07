import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from build_msix import ICON_PATH, _generate_package_icons


class TestBuildMsixIcons(unittest.TestCase):
    def test_package_square_icon_matches_executable_icon(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            assets_dir = Path(temp_dir)
            _generate_package_icons(assets_dir)

            with Image.open(ICON_PATH) as source:
                expected = source.convert("RGBA").resize(
                    (44, 44), Image.Resampling.LANCZOS
                )
            with Image.open(assets_dir / "Square44x44Logo.png") as actual:
                self.assertEqual(actual.size, (44, 44))
                self.assertIsNone(ImageChops.difference(expected, actual).getbbox())


if __name__ == "__main__":
    unittest.main()
