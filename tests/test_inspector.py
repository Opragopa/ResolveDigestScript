import unittest
from unittest.mock import MagicMock, patch

from resolve_digest import inspector
from resolve_digest.fusion import ResolveUpdateError
from test_fusion import Composition, Node


class InspectorTests(unittest.TestCase):
    def setUp(self):
        project = patch('resolve_digest.fusion.current_project')
        host = patch('resolve_digest.fusion.resolve_host')
        template = patch('resolve_digest.inspector._template', return_value='Resolve Digest')
        self.addCleanup(project.stop)
        self.addCleanup(host.stop)
        self.addCleanup(template.stop)
        self.project = project.start().return_value
        host.start()
        self.template = template.start()
        self.timeline = self.project.GetCurrentTimeline.return_value
        self.timeline.GetName.return_value = '18 12 — Inspector'
        self.timeline.GetUniqueId.return_value = 'original'
        self.timeline.GetTrackCount.return_value = 1
        self.timeline.GetMarkInOut.return_value = {'video': {}, 'audio': {}}
        self.comp = Composition()
        self.comp.nodes.update(DigestTitle=Node(), DigestValues=Node())
        self.clip = MagicMock()
        self.clip.GetFusionCompByIndex.return_value = self.comp
        self.timeline.GetItemListInTrack.return_value = [self.clip]
        self.create = self.project.GetMediaPool.return_value.CreateEmptyTimeline
        self.project.GetTimelineCount.return_value = 0
        self.inserted = MagicMock()
        self.inserted.GetDuration.return_value = 1500
        self.inserted.GetTrackTypeAndIndex.return_value = ['video', 1]
        self.inserted.GetFusionCompByIndex.return_value = self.comp
        self.create.return_value.InsertFusionTitleIntoTimeline.return_value = self.inserted

    def test_existing_issue_uses_native_title_without_duplicate(self):
        self.assertIs(inspector.target_composition('Daydzhest_18_12.docx'), self.comp)
        self.create.assert_not_called()
        self.template.assert_not_called()

    def test_different_issue_creates_new_timeline_preserving_old_clip(self):
        self.assertIs(inspector.target_composition('Daydzhest_25_12.docx'), self.comp)
        self.create.assert_called_once_with('25 12 — Inspector')
        self.timeline.DeleteClips.assert_not_called()
        self.timeline.InsertFusionTitleIntoTimeline.assert_not_called()
        new = self.create.return_value
        new.SetMarkInOut.assert_called_once_with(0, 1499)
        new.InsertFusionTitleIntoTimeline.assert_called_once_with('Resolve Digest')
        new.ClearMarkInOut.assert_called_once_with('all')

    def test_empty_timeline_and_repeat_even_after_rename(self):
        self.timeline.GetItemListInTrack.return_value = []
        self.timeline.InsertFusionTitleIntoTimeline.return_value = self.inserted
        inspector.target_composition('25_12.docx')
        self.timeline.GetName.return_value = 'Пятница'
        self.timeline.GetItemListInTrack.return_value = [self.inserted]
        self.assertIs(inspector.target_composition('25_12.docx'), self.comp)
        self.create.assert_not_called()
        self.timeline.InsertFusionTitleIntoTimeline.assert_called_once()

    def test_timeline_switch_aborts_before_modifications(self):
        with self.assertRaisesRegex(ResolveUpdateError, 'сменился'):
            inspector.target_composition('18_12.docx', expected_timeline='other')
        self.create.assert_not_called()
        self.template.assert_not_called()

    def test_insert_failure_clears_only_our_marks(self):
        self.timeline.GetItemListInTrack.return_value = []
        self.timeline.GetMarkInOut.return_value = {'video': {'in': 123, 'out': 234}}
        self.create.return_value.InsertFusionTitleIntoTimeline.return_value = None
        with self.assertRaisesRegex(ResolveUpdateError, 'не вставил'):
            inspector.target_composition('25_12.docx')
        self.create.return_value.ClearMarkInOut.assert_called_once_with('all')
        self.timeline.ClearMarkInOut.assert_not_called()

    def test_wrap_local_graph_without_copying_render_preferences(self):
        export = ('Composition {\n\tTools = {\n\t\tFinal = Merge {},\n\t\tMediaOut1 = Saver {\n'
                  '\t\t\tInput = Input { SourceOp = "Final", Source = "Output", }\n'
                  '\t\t}\n\t},\n\tPrefs = { Cache = "private" }\n}')
        result = inspector._title_setting(export)
        self.assertEqual(result.count('= InstanceInput'), 5)
        self.assertIn('MainOutput1 = InstanceOutput { SourceOp = "Final"', result)
        self.assertIn('Final = Merge', result)
        self.assertNotIn('Saver', result)
        self.assertNotIn('private', result)
        with self.assertRaises(ResolveUpdateError):
            inspector._title_setting(export.replace('Saver', 'Merge'))
