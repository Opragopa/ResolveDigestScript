import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from resolve_digest.gaps import GapEditor, ResolveUpdateError
from resolve_digest.options import ask_windows_options


class GapEditorTests(unittest.TestCase):
    def setUp(self):
        project = patch('resolve_digest.gaps.current_project')
        self.addCleanup(project.stop)
        self.timeline = project.start().return_value.GetCurrentTimeline.return_value
        self.timeline.GetUniqueId.return_value = 'digest'
        clip = MagicMock()
        self.timeline.GetItemListInTrack.return_value = [clip]
        comp = clip.GetFusionCompByIndex.return_value
        self.values = {'GapPx': 100, **{f'Offset{i:02d}': 0 for i in range(1, 6)}}
        self.macro = MagicMock()
        self.macro.GetInput.side_effect = self.values.get
        self.macro.SetInput.side_effect = self.values.__setitem__
        def find(name):
            if name == 'DigestTitle':
                return getattr(self, 'inspector', None)
            if name == 'DigestLayout':
                return self.macro
            node = MagicMock()
            node.GetInput.return_value = 'News'
            node.Center.GetExpression.return_value = 'DigestLayout.Offset' + name[-2:]
            return node
        comp.FindTool.side_effect = find

    def test_absolute_gap_changes_one_offset_and_restores_it(self):
        self.values['Offset03'] = -5
        editor = GapEditor()
        editor.set_gap(3, 70)
        self.macro.SetInput.assert_called_once_with('Offset03', -30)
        self.assertEqual([editor.read(i) for i in range(1, 6)], [100, 100, 70, 100, 100])
        editor.set_gap(3, editor.initial[2])
        self.assertEqual(self.values['Offset03'], -5)

    def test_no_writes_after_timeline_change(self):
        editor = GapEditor()
        self.timeline.GetUniqueId.return_value = 'different'
        with self.assertRaises(ResolveUpdateError):
            editor.set_gap(1, 20)
        self.macro.SetInput.assert_not_called()

    def test_title_writes_published_gap_without_overwriting_offset_expression(self):
        values = {f'Gap{i:02d}': 100 for i in range(1, 6)}
        self.inspector = MagicMock()
        self.inspector.GetInput.side_effect = values.get
        self.inspector.SetInput.side_effect = values.__setitem__
        editor = GapEditor()
        editor.set_gap(2, 55)
        self.inspector.SetInput.assert_called_once_with('Gap02', 55)
        self.macro.SetInput.assert_not_called()
        self.assertEqual(editor.read(2), 55)

    def test_open_panel_does_not_replace_preferences(self):
        with tempfile.TemporaryDirectory() as folder, patch(
                'resolve_digest.options.subprocess.run') as run, patch(
                'resolve_digest.options.subprocess.CREATE_NO_WINDOW', 0, create=True):
            path = Path(folder) / 'resolve_digest.local.json'
            path.write_text('{"body_gap_pixels": 90}')
            run.return_value.returncode = 0
            run.return_value.stdout = '{"action":"edit_gaps"}'
            self.assertEqual(ask_windows_options(folder), {'action': 'edit_gaps'})
            self.assertEqual(path.read_text(), '{"body_gap_pixels": 90}')
