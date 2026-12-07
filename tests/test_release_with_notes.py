import unittest

from release_with_notes import generate_release_notes, insert_release_note


class TestReleaseNotes(unittest.TestCase):
    def test_generates_notes_from_commits_and_uncommitted_files(self):
        title, highlights = generate_release_notes(
            "minor",
            ["feat(ui): Add theme switch", "fix: reduce tracking jitter"],
            ["gazerig/tracker.py"],
        )

        self.assertEqual(title, "Yeni Özellikler ve İyileştirmeler")
        self.assertEqual(
            highlights,
            [
                "Yeni özellikler eklendi.",
                "Bazı sorunlar giderildi.",
                "Baş ve göz takibi iyileştirildi.",
            ],
        )

    def test_release_notes_never_include_english_commit_details(self):
        _, highlights = generate_release_notes(
            "patch",
            [
                "feat: Add support for a new camera",
                "fix: resolve crash in tracker",
                "internal implementation detail",
            ],
            ["build_msix.py", "tests/test_tracker.py"],
        )

        self.assertEqual(
            highlights,
            ["Yeni özellikler eklendi.", "Bazı sorunlar giderildi."],
        )

    def test_generates_default_note_when_release_has_no_descriptive_changes(self):
        title, highlights = generate_release_notes(
            "patch", ["Oculo v1.5.28"], []
        )

        self.assertEqual(title, "Hata Düzeltmeleri ve İyileştirmeler")
        self.assertEqual(
            highlights, ["Bakım ve kararlılık iyileştirmeleri yapıldı."]
        )

    def test_inserts_new_note_first_and_preserves_existing_entries(self):
        source = (
            "CHANGELOG: Dict[str, ReleaseNote] = {\n"
            '    "1.0.0": {"title": "Old", "date": "2025", "highlights": []},\n'
            "}\n"
        )

        updated = insert_release_note(
            source, "1.1.0", "Yeni özellik", ["Kısa açıklama"], 2026
        )

        compile(updated, "<changelog>", "exec")
        self.assertLess(updated.index('"1.1.0"'), updated.index('"1.0.0"'))
        self.assertIn('"title": "Yeni özellik"', updated)
        self.assertIn('"Kısa açıklama"', updated)
        self.assertIn('"1.0.0"', updated)

    def test_rejects_duplicate_version(self):
        source = (
            "CHANGELOG: Dict[str, ReleaseNote] = {\n"
            '    "1.1.0": {"title": "Already exists"},\n'
            "}\n"
        )

        with self.assertRaisesRegex(ValueError, "zaten mevcut"):
            insert_release_note(source, "1.1.0", "Yeni", ["Not"], 2026)


if __name__ == "__main__":
    unittest.main()
