import unittest
from unittest.mock import patch

from resolve_digest.typography import prevent_hanging_russian_prepositions as format_text


class TypographyTests(unittest.TestCase):
    def test_model_extends_short_word_rules(self):
        text = "Среди студентов после встречи около зала"
        self.assertEqual(format_text(text), "Среди студентов после встречи около зала")
        with patch("resolve_digest.typography.model", return_value={}):
            self.assertEqual(format_text(text), text)

    def test_numeric_groups_initials_and_units(self):
        self.assertEqual(format_text("им. А. С. Пушкина, № 5, 23 декабря, 10 000 км, 50 %"),
                         "им. А. С. Пушкина, № 5, 23 декабря, 10 000 км, 50 %")

    def test_keep_particles_on_left_and_prepositions_on_right(self):
        self.assertEqual(format_text("Пришёл бы в зал — и на стадион"),
                         "Пришёл бы в зал — и на стадион")

    def test_never_joins_paragraphs_or_changes_punctuation(self):
        text = "В Политехе\nиз-за дождя в «Зените».\nБез\nпереноса"
        result = format_text(text)
        self.assertEqual(result, "В Политехе\nиз-за дождя в «Зените».\nБез\nпереноса")
        self.assertEqual(result, format_text(result))
