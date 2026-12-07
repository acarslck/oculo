import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from build import _create_windows_icon
from build_msix import ICON_PATH, _generate_package_icons


class TestBuildMsixIcons(unittest.TestCase):
    def test_package_icons_are_generated_from_canonical_png(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            assets_dir = Path(temp_dir)
            _generate_package_icons(assets_dir)

            for filename, size in (
                ("Square44x44Logo.png", 44),
                ("Square71x71Logo.png", 71),
                ("Square150x150Logo.png", 150),
                ("StoreLogo.png", 50),
            ):
                with self.subTest(filename=filename):
                    with Image.open(ICON_PATH) as source:
                        expected = source.convert("RGBA").resize(
                            (size, size), Image.Resampling.LANCZOS
                        )
                    with Image.open(assets_dir / filename) as actual:
                        self.assertEqual(actual.size, (size, size))
                        self.assertIsNone(
                            ImageChops.difference(expected, actual).getbbox()
                        )

            with Image.open(ICON_PATH) as source:
                icon = source.convert("RGBA")
                expected_wide = Image.new("RGBA", (310, 150), (0, 0, 0, 0))
                expected_wide.alpha_composite(
                    icon.resize((150, 150), Image.Resampling.LANCZOS), (80, 0)
                )
                expected_splash = Image.new("RGBA", (620, 300), (0, 0, 0, 0))
                expected_splash.alpha_composite(
                    icon.resize((300, 300), Image.Resampling.LANCZOS), (160, 0)
                )

            for filename, expected in (
                ("Wide310x150Logo.png", expected_wide),
                ("SplashScreen.png", expected_splash),
            ):
                with self.subTest(filename=filename):
                    with Image.open(assets_dir / filename) as actual:
                        self.assertIsNone(
                            ImageChops.difference(expected, actual).getbbox()
                        )


class TestWindowsIcon(unittest.TestCase):
    def test_windows_ico_is_generated_from_canonical_png(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "oculo.ico"
            _create_windows_icon(str(ICON_PATH), str(output_path))

            with Image.open(output_path) as icon:
                self.assertEqual(icon.format, "ICO")
                self.assertEqual(
                    icon.ico.sizes(),
                    {(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)},
                )


if __name__ == "__main__":
    unittest.main()
