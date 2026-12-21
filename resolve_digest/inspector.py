"""Prepare a native Edit title only after a complete five-story download."""
from pathlib import Path
import re
import tempfile

from . import fusion
from .fusion import ResolveUpdateError
from .output import DAY_MONTH_RE


def _title_setting(export):
    """Wrap the local V1 graph, leaving MediaOut creation to Resolve."""
    start = re.search(r"^\tTools = (?:ordered\(\) )?\{\n", export, re.M)
    if not start:
        raise ResolveUpdateError("Не найден граф в экспорте Fusion.")
    body, separator, _ = export[start.end():].partition("\n\t},")
    if not separator:
        raise ResolveUpdateError("Неполный экспорт графа Fusion.")
    outputs = list(re.finditer(r"^\t\t\w+ = (?:Saver|MediaOut) \{.*?^\t\t\},?", body, re.M | re.S))
    if len(outputs) != 1 or re.search(r"^\t\t(?:DigestTitle|DigestValues) = ", body, re.M):
        raise ResolveUpdateError("Нужен шаблон дайджеста с одним MediaOut.")
    output = outputs[0]
    source = re.search(r'Input = Input \{\s*SourceOp = "(\w+)",\s*Source = "(\w+)"', output.group())
    if not source:
        raise ResolveUpdateError("Проверьте подключение MediaOut в шаблоне.")
    body = (body[:output.start()] + body[output.end():]).rstrip().rstrip(",")
    inputs, controls = [], []
    for i in range(1, 6):
        key, label = f"Gap{i:02d}", f"Новость {i} (px)"
        inputs.append(f'{key} = InstanceInput {{ SourceOp = "DigestValues", Source = "{key}", '
                      f'Name = "{label}", Default = 80, Page = "Controls" }}')
        controls.append(f'{key} = {{ LINKS_Name = "{label}", LINKID_DataType = "Number", '
                        'INPID_InputControl = "SliderControl", ICS_ControlPage = "Controls", '
                        'INP_Integer = true, INP_Default = 80, INP_MinScale = 0, INP_MaxScale = 300, '
                        'INP_MinAllowed = -500, INP_MaxAllowed = 1000 }')
    return (
        "{ Tools = ordered() { DigestTitle = GroupOperator {\n"
        "Inputs = ordered() { " + ",\n".join(inputs) + " },\n"
        'Outputs = { MainOutput1 = InstanceOutput { SourceOp = "' + source[1] +
        '", Source = "' + source[2] + '", Name = "Output" } },\n'
        "ViewInfo = GroupInfo { Pos = { 0, 0 } },\n"
        "Tools = ordered() {\n" + body + ",\n"
        "DigestValues = Custom { UserControls = ordered() { " + ",\n".join(controls) +
        " } } } } } }\n"
    )


def _template(host, source_clip):
    folder = Path(host.Fusion().MapPath("Templates:/")) / "Edit" / "Titles"
    target = folder / "Resolve Digest.setting"
    for path in [target, *sorted(folder.glob("Resolve Digest *.setting"))]:
        if path.is_file():
            contents = path.read_text(encoding="utf-8-sig")
            if "DigestTitle = GroupOperator" in contents and "DigestValues = Custom" in contents:
                return path.stem
    if not source_clip or target.exists():
        raise ResolveUpdateError("Не найден титр Resolve Digest. Откройте исходный шаблон с пятью новостями на V1.")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "digest.comp"
        if not source_clip.ExportFusionComp(str(path), 1):
            raise ResolveUpdateError("Resolve не экспортировал исходную композицию.")
        setting = _title_setting(path.read_text(encoding="utf-8-sig"))
    folder.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as file:
        file.write(setting)
    return target.stem


def _date(name):
    match = DAY_MONTH_RE.search(name)
    return "%02d %02d" % tuple(map(int, match.groups())) if match else None


def _empty(timeline):
    return not any(timeline.GetItemListInTrack(kind, i)
                   for kind in ("video", "audio", "subtitle")
                   for i in range(1, (timeline.GetTrackCount(kind) or 0) + 1))


def _new_name(project, date):
    names = {project.GetTimelineByIndex(i).GetName() for i in range(1, project.GetTimelineCount() + 1)}
    base = (date or "Дайджест") + " — Inspector"
    name = base
    n = 2
    while name in names:
        name = f"{base} ({n})"
        n += 1
    return name


def target_composition(docx, clip_name=None, expected_timeline=None):
    """Reuse the current issue or insert on an empty timeline. Never overwrite another issue."""
    project = fusion.current_project()
    timeline = project.GetCurrentTimeline()
    if expected_timeline is not None and (timeline.GetUniqueId() if timeline else "") != expected_timeline:
        raise ResolveUpdateError("Во время загрузки сменился таймлайн. Откройте нужный выпуск и повторите запуск.")
    date = _date(Path(docx).stem)
    source = None
    if timeline and timeline.GetTrackCount("video"):
        for clip in timeline.GetItemListInTrack("video", 1) or []:
            if clip_name and clip.GetName() != clip_name:
                continue
            comp = clip.GetFusionCompByIndex(1)
            if not comp or not comp.FindTool("title_01"):
                continue
            fusion.validate_composition(comp)
            controller = comp.FindTool("DigestTitle")
            if controller:
                # Empty timelines may have arbitrary user-defined names.
                issue = controller.GetData("ResolveDigest.Issue") or _date(timeline.GetName())
                if clip_name or (date and issue == date):
                    return comp
            source = clip
            break
    if clip_name and not source:
        raise ResolveUpdateError("Не найден шаблон V1: " + clip_name)
    host = fusion.resolve_host()
    title = _template(host, source)
    if not timeline or not _empty(timeline) or any((timeline.GetMarkInOut() or {}).values()):
        timeline = project.GetMediaPool().CreateEmptyTimeline(_new_name(project, date))
        if not timeline or not project.SetCurrentTimeline(timeline):
            raise ResolveUpdateError("Resolve не создал таймлайн для нового выпуска.")
    if not host.OpenPage("edit") or not timeline.SetCurrentTimecode(timeline.GetStartTimecode()):
        raise ResolveUpdateError("Не удалось открыть начало таймлайна на Edit.")
    # This digest template has five animated segments of 300 frames each.
    if not timeline.SetMarkInOut(0, 1499):
        raise ResolveUpdateError("Не удалось задать длительность титра.")
    try:
        clip = timeline.InsertFusionTitleIntoTimeline(title)
    finally:
        timeline.ClearMarkInOut("all")
    if not clip:
        raise ResolveUpdateError("Resolve не вставил титр из библиотеки Titles: " + title)
    if clip.GetDuration() != 1500 or clip.GetTrackTypeAndIndex()[1] != 1:
        raise ResolveUpdateError("Проверьте вставку титра на V1 и длительность 1500 кадров.")
    comp = clip.GetFusionCompByIndex(1)
    if not comp or not comp.FindTool("DigestTitle") or not comp.FindTool("DigestValues"):
        raise ResolveUpdateError("У титра отсутствуют регуляторы Inspector.")
    fusion.validate_composition(comp)
    if date:
        comp.FindTool("DigestTitle").SetData("ResolveDigest.Issue", date)
    timeline.SetCurrentTimecode(timeline.GetStartTimecode())
    return comp
