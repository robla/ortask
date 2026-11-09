"""Org syntax: the heading regexes, the task model, and the text parsers.

Moved here from ``ortasklib.core`` so that ``orglib`` depends on nothing beyond
the standard library. ``ortasklib.core`` re-exports every name defined here, so
callers that still say ``core.parse_org`` keep working unchanged.

Everything in this module operates on strings and lists of strings. File
discovery, atomic writes, and editor invocation stayed behind in
``ortasklib.core``, which is the division that lets this package stand alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

NUMERIC_ID_RE = re.compile(r"^t\d{4}(?:\.\d+)*$")
WEEK_ID_RE = re.compile(r"^tw(?:\d{2}|\d{4})[Ww]\d{2}(?:\.\d+)*$")
BARE_WEEK_ID_RE = re.compile(r"^(?:\d{2}|\d{4})[Ww]\d{2}(?:\.\d+)*$")
WEEK_ID_PARTS_RE = re.compile(
    r"^tw(?P<year>\d{2}|\d{4})[Ww](?P<week>\d{2})(?P<suffix>(?:\.\d+)*)$"
)
# Identifier grammar (docs/identifiers.md). Every form is ``t`` plus a core,
# optionally followed by dotted numeric children. The newer prefixes carry a
# hyphen (``tb-``, ``tc-``, ``th-``) so that ordinary words never match.
BASE60_DIGITS = (
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwx"
)
_B60 = "[0-9A-Za-x]"
_NUMERIC_CORE = r"\d{4}"
_WEEK_CORE = r"w(?:\d{2}|\d{4})[Ww]\d{2}"
# b1060time: UTC date, "-", then base60 hour (0-23, so 0-9A-N), minute, second.
_TIMESTAMP = (
    r"\d{4}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
    rf"-[0-9A-N]{_B60}{{2}}"
)
_TB_CORE = rf"b-{_TIMESTAMP}(?:-{_B60}{{5}})?"
_TH_CORE = r"h-[0-9a-f]{1,64}"
_BASE_CORE = f"(?:{_NUMERIC_CORE}|{_WEEK_CORE}|{_TB_CORE}|{_TH_CORE})"
# A tc- identifier embeds the identifier it disambiguates, minus its "t". A
# tc- that clashes again nests; the regex allows a few levels, which is far
# more than conflict repair should ever produce.
TC_NESTING_LIMIT = 4


def _tc_core(depth: int) -> str:
    inner = _BASE_CORE
    for _ in range(depth):
        inner = f"(?:c-{_B60}{{5}}-{inner}|{_BASE_CORE})"
    return f"c-{_B60}{{5}}-{inner}"


_ID_CORE = f"(?:{_BASE_CORE}|{_tc_core(TC_NESTING_LIMIT - 1)})"
TASK_ID_PATTERN = rf"t{_ID_CORE}(?:\.\d+)*"
TASK_ID_RE = re.compile(rf"^{TASK_ID_PATTERN}$")
TB_ID_RE = re.compile(rf"^t{_TB_CORE}(?:\.\d+)*$")
TC_ID_RE = re.compile(rf"^t{_tc_core(TC_NESTING_LIMIT - 1)}(?:\.\d+)*$")
TH_ID_RE = re.compile(rf"^t{_TH_CORE}(?:\.\d+)*$")
# A transient CLI selector naming the task heading on a 1-based source line.
# Never an identifier: it is not part of TASK_ID_PATTERN.
LINE_SELECTOR_RE = re.compile(r"^l(?P<line>\d+)$")

TASK_STATES = ("TODO", "DONE", "MOOT", "SUPERSEDED")
TERMINAL_STATES = frozenset({"DONE", "MOOT", "SUPERSEDED"})
TASK_STATE_PATTERN = "|".join(TASK_STATES)

# State, optional priority, optional identifier, title, optional tags. The
# identifier is a whole token right after the state and priority; anything else
# there is title text. A heading may have an empty title.
HEADING_RE = re.compile(
    r"^(?P<stars>\*+)\s+"
    rf"(?P<state>{TASK_STATE_PATTERN})(?=\s|$)\s*"
    r"(?:\[#(?P<priority>[A-C])\](?=\s|$)\s*)?"
    rf"(?:(?P<id>{TASK_ID_PATTERN})(?=\s|$)\s*)?"
    r"(?P<text>.*?)(?:\s*(?<=\s):(?P<tags>[\w:]+):)?\s*$"
)

# Matches any org heading under * Tasks (with or without a TODO keyword / ID)
BARE_HEADING_RE = re.compile(r"^(?P<stars>\*{2,})\s+(?P<rest>.+)$")
ORG_HEADING_RE = re.compile(r"^\*+\s+")

TASKS_HEADING_RE = re.compile(r"^\*\s+Tasks\s*$")
TEMPLATE_HEADING_RE = re.compile(r"^\*\s+Template\s*$")
DIRECTORIES_HEADING_RE = re.compile(r"^\*\s+Directories\s*$")
TOPLEVEL_HEADING_RE = re.compile(r"^\*\s")
LIST_BULLET_RE = re.compile(r"^[-+]\s+")
ANY_HEADING_RE = re.compile(r"^(?P<stars>\*+)[ \t]+(?P<title>.*?)[ \t]*$")
TRAILING_TAGS_RE = re.compile(r"\s+:(?:[^\s:]+:)+\s*$")
# A leading Org priority cookie on a heading. One character rather than [A-C]:
# Org's priority range is configurable and may be numeric, and a cookie this
# does not strip is a heading that stops matching its own name.
LEADING_PRIORITY_RE = re.compile(r"^\[#(?P<priority>[A-Za-z0-9])\]\s*")
PROPERTY_DRAWER_START_RE = re.compile(r"^\s*:PROPERTIES:\s*$", re.IGNORECASE)
PROPERTY_DRAWER_END_RE = re.compile(r"^\s*:END:\s*$", re.IGNORECASE)
PROPERTY_RE = re.compile(r"^\s*:(?P<name>[^\s:]+):\s*(?P<value>.*?)\s*$")


class OrgStructureError(ValueError):
    """Raised when an addressed Org structure is ambiguous."""


@dataclass(frozen=True)
class SourceSpan:
    """A half-open source range with zero-based, end-exclusive line indices."""

    start: int
    end: int
    start_line: int
    end_line: int


@dataclass(frozen=True)
class DirectoriesSection:
    """One source-backed direct-child ``Directories`` subtree."""

    span: SourceSpan
    entries: tuple[str, ...]


@dataclass(frozen=True)
class ProjectDirectories:
    """The result of looking up one project in a registry index.

    ``project_span`` is ``None`` when the project heading is absent. A present
    project with ``section=None`` has no direct-child ``Directories`` section.
    A present section with no entries is represented by an empty tuple.
    """

    project: str
    project_span: SourceSpan | None
    section: DirectoriesSection | None

    @property
    def project_found(self) -> bool:
        return self.project_span is not None

    @property
    def section_found(self) -> bool:
        return self.section is not None


@dataclass(frozen=True)
class ProjectSection:
    """One source-backed top-level project section in a registry index.

    ``name`` is the heading with its priority cookie and trailing tags removed,
    which is what joins the section to a registry entry. ``properties`` keeps
    every drawer entry in source order, including ones this package assigns no
    meaning to and repeats of one key, so a reader can report what it found and
    a writer can put back what it did not change.

    Spans are half-open character offsets into the parsed text: ``span`` covers
    the whole subtree, ``heading_span`` the heading line alone, and
    ``drawer_span`` the ``:PROPERTIES:`` block including both delimiters.
    """

    name: str
    span: SourceSpan
    heading_span: SourceSpan
    priority: str | None = None
    tags: tuple[str, ...] = ()
    properties: tuple[tuple[str, str], ...] = ()
    drawer_span: SourceSpan | None = None

    def property_values(self, name: str) -> tuple[str, ...]:
        """Every value recorded for ``name``, case-insensitively, in order."""
        wanted = name.casefold()
        return tuple(
            value for key, value in self.properties if key.casefold() == wanted
        )

    def property_value(self, name: str) -> str | None:
        """The first value recorded for ``name``, or ``None``."""
        values = self.property_values(name)
        return values[0] if values else None

    @property
    def description(self) -> str | None:
        return self.property_value("DESCRIPTION")

    @property
    def task_file(self) -> str | None:
        """The recorded task-file mirror.

        Non-normative by design: nothing may discover or open a task file from
        this value. See ``docs/ptui.md``.
        """
        return self.property_value("TASK_FILE")


def canonical_id(task_id: str) -> str:
    """Return a comparison key for IDs; week IDs normalize year and W/w.

    Every other form compares exactly, including a weekly identifier embedded
    in a ``tc-`` identifier.
    """
    match = WEEK_ID_PARTS_RE.match(task_id)
    if match:
        year = match.group("year")[-2:]
        return f"tw{year}w{match.group('week')}{match.group('suffix')}"
    return task_id


@dataclass
class TodoItem:
    """One task heading.

    ``id`` is ``None`` for a heading without an identifier. ``ref`` is a
    document-local selector that always names exactly this heading in the text
    it was parsed from: the identifier when it is unique, otherwise ``lLINE``.
    ``clash`` is true when another task in the same scope shares the
    identifier.
    """

    level: int
    state: str
    id: str | None
    text: str
    priority: str | None = None
    tags: str | None = None
    line_num: int = 0
    body_lines: list[str] = field(default_factory=list)
    ref: str = ""
    clash: bool = False


def find_tasks_range(lines: list[str]) -> tuple[int, int]:
    """Return (start, end) line indices for the * Tasks subtree.

    start is the index of the ``* Tasks`` heading itself.
    end is the index of the next top-level heading, or len(lines).
    """
    start = None
    for i, line in enumerate(lines):
        if TASKS_HEADING_RE.match(line):
            start = i
            break
    if start is None:
        return -1, -1
    for i in range(start + 1, len(lines)):
        if re.match(r"^\*\s+", lines[i]) and not TASKS_HEADING_RE.match(lines[i]):
            return start, i
    return start, len(lines)


def find_template_range(lines: list[str]) -> tuple[int, int]:
    """Return (start, end) line indices for the first ``* Template`` subtree.

    ``start`` is the index of the ``* Template`` heading itself; ``end`` is the
    index of the next top-level heading, or ``len(lines)``. Returns ``(-1, -1)``
    when there is no ``* Template`` heading. Mirrors :func:`find_tasks_range`
    so template application can copy raw template lines without parsing them
    into ``TodoItem`` records.
    """
    start = None
    for i, line in enumerate(lines):
        if TEMPLATE_HEADING_RE.match(line):
            start = i
            break
    if start is None:
        return -1, -1
    for i in range(start + 1, len(lines)):
        if re.match(r"^\*\s+", lines[i]) and not TEMPLATE_HEADING_RE.match(lines[i]):
            return start, i
    return start, len(lines)


def count_template_sections(lines: list[str]) -> int:
    """Count top-level ``* Template`` headings (used to reject 0 or >1)."""
    return sum(1 for line in lines if TEMPLATE_HEADING_RE.match(line))


def _strip_directory_entry(line: str) -> str:
    """Strip the optional Org decoration around one ``* Directories`` entry.

    Entries are usually written as subheadings with ``file:`` links
    (``** file:~/src/ortask``), but a bare path, a list bullet, and Org link
    brackets are all accepted so the section stays comfortable to hand-edit.
    """
    entry = line.strip().lstrip("*").strip()
    entry = LIST_BULLET_RE.sub("", entry)
    if entry.startswith("[[") and "]]" in entry:
        entry = entry[2:entry.index("]]")].split("][")[0].strip()
    if entry.startswith("file:"):
        entry = entry[len("file:"):].strip()
    return entry


def parse_directories(text: str) -> list[str] | None:
    """Return the raw entries under a top-level ``* Directories`` heading.

    Returns ``None`` when the text has no such section, which is different from
    an empty list for a section that exists but lists nothing. The section runs
    until the next top-level heading. Blank lines and ``#`` comments are
    skipped; everything else is stripped of Org decoration but left otherwise
    unexpanded, since resolving a path needs a project root this module has no
    opinion about.
    """
    entries: list[str] | None = None
    for line in text.splitlines():
        if DIRECTORIES_HEADING_RE.match(line):
            entries = []
            continue
        if entries is None:
            continue
        if TOPLEVEL_HEADING_RE.match(line):
            break
        entry = _strip_directory_entry(line)
        if not entry or entry.startswith("#"):
            continue
        entries.append(entry)
    return entries


@dataclass(frozen=True)
class _SourceLine:
    text: str
    start: int


@dataclass(frozen=True)
class _Heading:
    line: int
    level: int
    title: str


def _source_lines(text: str) -> list[_SourceLine]:
    lines: list[_SourceLine] = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        end = offset + len(raw_line)
        lines.append(_SourceLine(raw_line.rstrip("\r\n"), offset))
        offset = end
    return lines


def _headings(lines: list[_SourceLine]) -> list[_Heading]:
    headings: list[_Heading] = []
    for line_num, line in enumerate(lines):
        match = ANY_HEADING_RE.match(line.text)
        if match:
            headings.append(
                _Heading(line_num, len(match.group("stars")), match.group("title"))
            )
    return headings


def project_heading_name(title: str) -> str:
    """The name a project heading claims, with Org decoration removed.

    A heading may carry a priority cookie for ``ptui`` ordering and trailing
    tags, neither of which is part of the registry entry name: ``* [#A] ortask
    :work:`` and ``* ortask`` name the same project.

    This is the one place that decoration is stripped. Callers that compare a
    heading against a registry entry name must come through here rather than
    normalizing their own way, or a form one of them handles becomes a form the
    other reports as a stranger.
    """
    without_tags = TRAILING_TAGS_RE.sub("", title)
    return LEADING_PRIORITY_RE.sub("", without_tags.strip()).strip()


def _span(
    lines: list[_SourceLine], start_line: int, end_line: int, text_length: int
) -> SourceSpan:
    start = lines[start_line].start
    end = lines[end_line].start if end_line < len(lines) else text_length
    return SourceSpan(start, end, start_line, end_line)


def _heading_lines(headings: list[_Heading]) -> str:
    return ", ".join(str(heading.line + 1) for heading in headings)


def _heading_tags(title: str) -> tuple[str, ...]:
    match = TRAILING_TAGS_RE.search(title)
    if match is None:
        return ()
    return tuple(tag for tag in match.group(0).strip().strip(":").split(":") if tag)


def _heading_priority(title: str) -> str | None:
    match = LEADING_PRIORITY_RE.match(TRAILING_TAGS_RE.sub("", title).strip())
    return match.group("priority") if match else None


def _parse_property_drawer(
    lines: list[_SourceLine],
    start_line: int,
    end_line: int,
    name: str,
    text_length: int,
) -> tuple[SourceSpan | None, tuple[tuple[str, str], ...]]:
    """The drawer directly under a heading, and the properties it holds.

    Org puts a property drawer immediately after its heading, so that is where
    this looks. A drawer further down the section is refused rather than
    ignored: silently dropping metadata a person wrote is the worse failure.
    """
    first = start_line
    while first < end_line and not lines[first].text.strip():
        first += 1

    if first >= end_line or not PROPERTY_DRAWER_START_RE.match(lines[first].text):
        for later in range(first, end_line):
            if PROPERTY_DRAWER_START_RE.match(lines[later].text):
                raise OrgStructureError(
                    f"property drawer for project {name!r} must directly follow "
                    f"its heading; found one at line {later + 1}"
                )
        return None, ()

    properties: list[tuple[str, str]] = []
    closing: int | None = None
    for index in range(first + 1, end_line):
        line = lines[index].text
        if PROPERTY_DRAWER_END_RE.match(line):
            closing = index
            break
        if PROPERTY_DRAWER_START_RE.match(line):
            raise OrgStructureError(
                f"duplicate property drawer for project {name!r} at line "
                f"{index + 1}"
            )
        if not line.strip():
            continue
        match = PROPERTY_RE.match(line)
        if match is None:
            raise OrgStructureError(
                f"malformed property drawer line for project {name!r} at line "
                f"{index + 1}: {line.strip()!r}"
            )
        properties.append((match.group("name"), match.group("value")))

    if closing is None:
        raise OrgStructureError(
            f"unterminated property drawer for project {name!r} starting at "
            f"line {first + 1}"
        )
    return _span(lines, first, closing + 1, text_length), tuple(properties)


def _project_section(
    lines: list[_SourceLine],
    headings: list[_Heading],
    heading: _Heading,
    text_length: int,
) -> ProjectSection:
    """Build one :class:`ProjectSection` from an already-located heading."""
    section_end = next(
        (
            other.line
            for other in headings
            if other.line > heading.line and other.level == 1
        ),
        len(lines),
    )
    body_end = next(
        (
            other.line
            for other in headings
            if heading.line < other.line < section_end
        ),
        section_end,
    )
    name = project_heading_name(heading.title)
    drawer_span, properties = _parse_property_drawer(
        lines, heading.line + 1, body_end, name, text_length
    )
    return ProjectSection(
        name=name,
        span=_span(lines, heading.line, section_end, text_length),
        heading_span=_span(lines, heading.line, heading.line + 1, text_length),
        priority=_heading_priority(heading.title),
        tags=_heading_tags(heading.title),
        properties=properties,
        drawer_span=drawer_span,
    )


def parse_project_sections(text: str) -> tuple[ProjectSection, ...]:
    """Every top-level section of a registry index, in source order.

    A faithful listing rather than a join: reserved headings such as ``Tasks``
    and repeated names are returned as they appear, because which headings name
    projects is the registry's question, not this package's. Use
    :func:`parse_project_section` to look one up by name with the duplicate
    check applied.
    """
    lines = _source_lines(text)
    headings = _headings(lines)
    return tuple(
        _project_section(lines, headings, heading, len(text))
        for heading in headings
        if heading.level == 1
    )


def parse_project_section(text: str, project: str) -> ProjectSection | None:
    """One project's top-level section, or ``None`` when it has none.

    Matched the way :func:`parse_project_directories` matches, so the two agree
    about which heading belongs to a project. Duplicate matching headings raise
    :class:`OrgStructureError` rather than resolving to the first.
    """
    project_name = project.strip()
    if not project_name:
        raise ValueError("project name must not be empty")

    lines = _source_lines(text)
    headings = _headings(lines)
    wanted = project_name.casefold()
    matches = [
        heading
        for heading in headings
        if heading.level == 1
        and project_heading_name(heading.title).casefold() == wanted
    ]
    if len(matches) > 1:
        raise OrgStructureError(
            f"duplicate project heading for {project_name!r} at lines "
            f"{_heading_lines(matches)}"
        )
    if not matches:
        return None
    return _project_section(lines, headings, matches[0], len(text))


def parse_project_directories(text: str, project: str) -> ProjectDirectories:
    """Locate one project's direct-child ``Directories`` section.

    Project headings are top-level, matched case-insensitively after stripping
    trailing Org tags. Only an exact ``** Directories`` child is configuration;
    deeper headings with that title are ignored. Duplicate matching project or
    direct-child section headings raise :class:`OrgStructureError` instead of
    silently choosing one.

    Returned spans are half-open character offsets into ``text``. Project and
    section spans contain their complete subtrees, ending immediately before
    the next same-or-higher-level heading.
    """
    project_name = project.strip()
    if not project_name:
        raise ValueError("project name must not be empty")

    lines = _source_lines(text)
    headings = _headings(lines)
    wanted = project_name.casefold()
    matches = [
        heading
        for heading in headings
        if heading.level == 1
        and project_heading_name(heading.title).casefold() == wanted
    ]
    if len(matches) > 1:
        raise OrgStructureError(
            f"duplicate project heading for {project_name!r} at lines "
            f"{_heading_lines(matches)}"
        )
    if not matches:
        return ProjectDirectories(project_name, None, None)

    project_heading = matches[0]
    project_end = next(
        (
            heading.line
            for heading in headings
            if heading.line > project_heading.line and heading.level == 1
        ),
        len(lines),
    )
    project_span = _span(lines, project_heading.line, project_end, len(text))

    sections = [
        heading
        for heading in headings
        if project_heading.line < heading.line < project_end
        and heading.level == 2
        and heading.title == "Directories"
    ]
    if len(sections) > 1:
        raise OrgStructureError(
            f"duplicate Directories heading for project {project_name!r} at lines "
            f"{_heading_lines(sections)}"
        )
    if not sections:
        return ProjectDirectories(project_name, project_span, None)

    section_heading = sections[0]
    section_end = next(
        (
            heading.line
            for heading in headings
            if section_heading.line < heading.line < project_end
            and heading.level <= 2
        ),
        project_end,
    )
    section_span = _span(lines, section_heading.line, section_end, len(text))
    entries: list[str] = []
    for line in lines[section_heading.line + 1 : section_end]:
        entry = _strip_directory_entry(line.text)
        if entry and not entry.startswith("#"):
            entries.append(entry)

    section = DirectoriesSection(section_span, tuple(entries))
    return ProjectDirectories(project_name, project_span, section)


def _parse_task_headings(lines: list[str], start: int, end: int) -> list[TodoItem]:
    items: list[TodoItem] = []
    active_item: TodoItem | None = None
    for i in range(start, end):
        m = HEADING_RE.match(lines[i])
        if m:
            active_item = TodoItem(
                level=len(m.group("stars")),
                state=m.group("state"),
                id=m.group("id"),
                text=m.group("text"),
                priority=m.group("priority"),
                tags=m.group("tags"),
                line_num=i,
            )
            items.append(active_item)
        elif ORG_HEADING_RE.match(lines[i]):
            active_item = None
        elif active_item is not None:
            # Non-heading lines belong to the most recent task's body
            active_item.body_lines.append(lines[i])

    _assign_refs(items)
    return items


def line_ref(line_num: int) -> str:
    """The ``lLINE`` selector for a zero-based source line index."""
    return f"l{line_num + 1}"


def _assign_refs(items: list[TodoItem]) -> None:
    counts: dict[str, int] = {}
    for item in items:
        if item.id is not None:
            key = canonical_id(item.id)
            counts[key] = counts.get(key, 0) + 1
    for item in items:
        if item.id is not None and counts[canonical_id(item.id)] == 1:
            item.ref = item.id
            item.clash = False
        else:
            item.ref = line_ref(item.line_num)
            item.clash = item.id is not None


def parse_org(text: str) -> list[TodoItem]:
    """Parse ortask-compatible task headings.

    If a top-level ``* Tasks`` section exists, parsing is scoped to that subtree.
    Otherwise, parse valid task headings from the whole file. This
    lets ordinary Org files participate without requiring a dedicated section.
    """
    lines = text.splitlines()
    start, end = find_tasks_range(lines)
    if start >= 0:
        return _parse_task_headings(lines, start + 1, end)
    return _parse_task_headings(lines, 0, len(lines))


# ---------------------------------------------------------------------------
# Per-file TODO keyword declarations
# ---------------------------------------------------------------------------

TODO_DECLARATION_RE = re.compile(
    r"^#\+(?P<keyword>TODO|SEQ_TODO|TYP_TODO):[ \t]*(?P<value>.*?)[ \t]*$",
    re.IGNORECASE,
)
SETUPFILE_RE = re.compile(r"^#\+SETUPFILE:", re.IGNORECASE)
BLOCK_BEGIN_RE = re.compile(r"^[ \t]*#\+begin_\S", re.IGNORECASE)
BLOCK_END_RE = re.compile(r"^[ \t]*#\+end_\S", re.IGNORECASE)
_KEYWORD_TOKEN_RE = re.compile(r"^(?P<name>[^\s(|]+)")


@dataclass(frozen=True)
class TodoDeclaration:
    """One ``#+TODO:``-style line and the keyword names it declares.

    ``active`` and ``terminal`` hold bare names, with shortcut and logging
    annotations such as ``WAIT(w@/!)`` stripped. Without a ``|``, Org makes the
    last keyword the terminal one, and so does this. ``separators`` counts the
    ``|`` characters, so a caller can refuse a line Org would read differently
    than it looks.
    """

    line_num: int
    keyword: str
    value: str
    active: tuple[str, ...]
    terminal: tuple[str, ...]
    separators: int


@dataclass(frozen=True)
class KeywordSettings:
    """Every keyword declaration in a file, plus whether a setup file is named.

    A ``#+SETUPFILE`` can declare keywords this text does not show, so its
    presence is reported rather than followed.
    """

    declarations: tuple[TodoDeclaration, ...]
    setupfile_line: int | None


def _keyword_names(value: str) -> tuple[str, ...]:
    names = []
    for token in value.split():
        match = _KEYWORD_TOKEN_RE.match(token)
        if match:
            names.append(match.group("name"))
    return tuple(names)


def parse_keyword_settings(text: str) -> KeywordSettings:
    """Find keyword declarations outside ``#+begin_``/``#+end_`` blocks."""
    declarations: list[TodoDeclaration] = []
    setupfile_line: int | None = None
    in_block = False
    for index, line in enumerate(text.splitlines()):
        if in_block:
            in_block = not BLOCK_END_RE.match(line)
            continue
        if BLOCK_BEGIN_RE.match(line):
            in_block = True
            continue
        if SETUPFILE_RE.match(line):
            if setupfile_line is None:
                setupfile_line = index
            continue
        match = TODO_DECLARATION_RE.match(line)
        if not match:
            continue
        value = match.group("value")
        separators = value.count("|")
        if separators:
            active_part, terminal_part = value.split("|", 1)
            active = _keyword_names(active_part)
            terminal = _keyword_names(terminal_part.replace("|", " "))
        else:
            names = _keyword_names(value)
            active, terminal = names[:-1], names[-1:]
        declarations.append(
            TodoDeclaration(
                line_num=index,
                keyword=match.group("keyword").upper(),
                value=value,
                active=active,
                terminal=terminal,
                separators=separators,
            )
        )
    return KeywordSettings(tuple(declarations), setupfile_line)
