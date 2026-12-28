from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.error import URLError
import json

import pytest

from tomorrow.domain import (
    Anchor,
    AnchorOverlapBlocker,
    Draft,
    Flex,
    FlexDoesNotFitBlocker,
    PlanBlockedError,
    describe_blocker,
    finalize_plan,
    parse_clock,
)
from tomorrow.library import activity_templates_dir
from tomorrow.defaults import DayBounds
from tomorrow.library import save_activity_template, save_day_template
from tomorrow.session import save_session, save_template_mode, template_mode_view
from tomorrow.name_times import parse_name_time
from tomorrow.plan import PLAN_FILENAME
from tomorrow.session import (
    add_anchor,
    add_draft,
    add_flex,
    add_todo,
    apply_named_day_template,
    apply_template,
    convert_flex_to_todo,
    convert_todo_to_anchor,
    convert_todo_to_flex,
    decline_template,
    drop_todo,
    edit_activity,
    edit_anchor,
    edit_bounds,
    edit_todo,
    drop_draft,
    edit_draft,
    edit_flex,
    drop_flex,
    FlexDoesNotFitError,
    insert_activity_template,
    load_session,
    suggest_activity,
    place_flex,
    unplace_flex,
    promote_checklist,
    promote_draft,
    reset_session,
    session_view,
    change_flex_duration,
    submit_session,
    redo_session,
    undo_session,
)


def _output_dir(tmp_path: Path) -> Path:
    return tmp_path / "Desktop"


def test_new_template_mode_uses_application_bounds_without_creating_session(
    tmp_path: Path,
) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "defaults.toml").write_text(
        'wake = "06:30"\nsleep = "23:00"\n', encoding="utf-8"
    )
    (tmp_path / "data" / "checklists").mkdir()
    (tmp_path / "data" / "checklists" / "morning.toml").write_text(
        'name = "Morning"\nitems = ["Water"]\n', encoding="utf-8"
    )

    view = template_mode_view(tmp_path, template_id=None)

    assert view["mode"] == "template"
    assert view["template_id"] is None
    assert view["name"] == ""
    assert view["weekday"] is None
    assert view["bounds"] == {"wake": "06:30", "sleep": "23:00"}
    assert view["checklists"] == [{"id": "morning", "name": "Morning", "items": ["Water"]}]
    assert not (tmp_path / "data" / "session.json").exists()


def test_template_mode_saves_reusable_data_without_changing_concrete_session(
    tmp_path: Path,
) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "defaults.toml").write_text(
        'wake = "06:30"\nsleep = "23:00"\n', encoding="utf-8"
    )
    save_day_template(tmp_path, name="Legacy", anchors=[{"name": "Old", "start": "08:00", "duration": 30}])
    output_dir = _output_dir(tmp_path)
    concrete = load_session(tmp_path, output_dir=output_dir)
    concrete["anchors"].append({"id": "concrete", "name": "Only plan", "start": "09:00", "duration_minutes": 30, "checklist": None})
    (tmp_path / "data" / "session.json").write_text(json.dumps(concrete), encoding="utf-8")

    result = save_template_mode(
        tmp_path,
        template_id="legacy",
        name="Edited",
        weekday=None,
        wake="07:00",
        sleep="22:30",
        anchors=[{"name": "New", "start": "10:00", "duration": 45}],
        flexes=[{"name": "Focus", "duration": 60}],
    )

    assert result["mode"] == "template"
    assert result["saved"] is True
    assert template_mode_view(tmp_path, template_id="legacy")["name"] == "Edited"
    assert json.loads((tmp_path / "data" / "session.json").read_text())["anchors"][0]["name"] == "Only plan"


def test_template_mode_save_leaves_open_plan_file_and_session_unchanged(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    output_dir = _output_dir(tmp_path)
    concrete = load_session(tmp_path, output_dir=output_dir)
    concrete["anchors"].append(
        {
            "id": "concrete",
            "name": "Open plan",
            "start": "09:00",
            "duration_minutes": 30,
            "checklist": None,
        }
    )
    save_session(tmp_path, concrete)
    plan_path = output_dir / PLAN_FILENAME
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text("open concrete plan", encoding="utf-8")

    before_session = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )
    before_plan = plan_path.read_bytes()

    save_template_mode(
        tmp_path,
        template_id=None,
        name="Reusable morning",
        weekday="monday",
        wake="07:00",
        sleep="22:00",
        anchors=[{"name": "Template anchor", "start": "08:00", "duration": 45}],
        flexes=[{"name": "Template flex", "duration": 30}],
    )

    assert json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    ) == before_session
    assert plan_path.read_bytes() == before_plan


def test_template_mode_saves_shared_planner_entries_with_safe_timing_fields(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    save_template_mode(
        tmp_path,
        template_id=None,
        name="Planner template",
        weekday=None,
        wake="06:00",
        sleep="23:00",
        anchors=[
            {"name": "Later", "start": "18:00", "duration_minutes": 30},
            {"name": "Earlier", "start": "08:00", "duration_minutes": 60},
            {"name": "Overlap", "start": "08:30", "duration_minutes": 15},
        ],
        flexes=[{"name": "First", "duration_minutes": 20, "start": None}],
    )

    entries = template_mode_view(tmp_path, template_id="planner-template")
    assert [entry["name"] for entry in entries["anchors"]] == [
        "Earlier",
        "Overlap",
        "Later",
    ]
    assert entries["flexes"] == [{"name": "First", "duration": 20}]


def test_template_mode_resolves_reference_overrides_and_keeps_missing_references(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    save_activity_template(
        tmp_path, name="Deep work", duration_minutes=90, checklist="focus-kit"
    )
    save_day_template(
        tmp_path,
        name="Tuesday",
        anchors=[
            {
                "activity": "deep-work",
                "shape": "anchor",
                "name": "Short focus",
                "start": "09:00",
                "duration": 45,
            },
            {"activity": "deleted"},
        ],
    )

    view = template_mode_view(tmp_path, template_id="tuesday")

    assert view["anchors"][0]["name"] == "Short focus"
    assert view["anchors"][0]["checklist"] == "focus-kit"
    assert view["anchors"][0]["broken"] is False
    assert view["anchors"][1]["broken"] is True
    assert view["anchors"][1]["activity"] == "deleted"


def test_template_mode_view_surfaces_unreferenced_daily_activities(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    save_activity_template(tmp_path, name="Deep Work", duration_minutes=90, daily=True)
    save_activity_template(tmp_path, name="Morning Walk", duration_minutes=30, daily=True)
    save_activity_template(tmp_path, name="Guitar Practice", duration_minutes=20, daily=True)
    save_activity_template(tmp_path, name="Doctor", duration_minutes=60, daily=False)

    # Save a template that already references Deep Work as an anchor
    save_day_template(
        tmp_path,
        name="Tuesday",
        anchors=[{"activity": "deep-work", "start": "09:00", "duration": 90}],
    )

    view = template_mode_view(tmp_path, template_id="tuesday")

    assert view["anchors"][0]["name"] == "Deep Work"
    assert view["anchors"][0]["daily"] is True

    # Morning Walk and Guitar Practice should be in daily_activities, but not Deep Work (already in anchors) or Doctor (not daily)
    daily_names = [a["name"] for a in view["daily_activities"]]
    assert "Morning Walk" in daily_names
    assert "Guitar Practice" in daily_names
    assert "Deep Work" not in daily_names
    assert "Doctor" not in daily_names


def _write_defaults(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "defaults.toml").write_text(
        'wake = "06:30"\nsleep = "23:00"\n', encoding="utf-8"
    )



def _write_checklist_library(tmp_path: Path) -> None:
    checklists_dir = tmp_path / "data" / "checklists"
    checklists_dir.mkdir()
    (checklists_dir / "gym-bag.toml").write_text(
        'name = "Gym bag"\nitems = ["Towel", "Lock"]\n', encoding="utf-8"
    )
    (checklists_dir / "sauna-kit.toml").write_text(
        'name = "Sauna kit"\nitems = ["Towel"]\n', encoding="utf-8"
    )


def _without_kind(items: list[dict]) -> list[dict]:
    """Strip the view-only `checklist_kind` key so raw document items compare equal."""

    return [{k: v for k, v in item.items() if k != "checklist_kind"} for item in items]


def _write_session(tmp_path: Path, document: dict) -> None:
    (tmp_path / "data" / "session.json").write_text(
        json.dumps(document), encoding="utf-8"
    )


def _write_tuesday_template(tmp_path: Path) -> None:
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "tuesday.toml").write_text(
        """
[[anchor]]
name = "Standup"
start = "07:00"
duration = 15
checklist = "morning-out"

[[flex]]
name = "Sauna"
duration = 30
checklist = "sauna-kit"
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_missing_session_file_opens_as_blank_session(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert document == {
        "plan_date": "2026-08-11",
        "bounds": {"wake": "06:30", "sleep": "23:00"},
        "template_offer": "pending",
        "drafts": [],
        "anchors": [],
        "flexes": [],
        "todos": [],
        "undo": {"past": [], "future": []},
        "icloud_seen": [],
    }
    assert not (tmp_path / "data" / "session.json").exists()


def test_blank_session_seeds_icloud_anchors_and_drafts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from datetime import time as _time

    _write_defaults(tmp_path)
    seen_calls = []

    def fake_import(data_dir, plan_date, *, existing_anchors):
        seen_calls.append((data_dir, plan_date))
        return ClassifiedIcloudItems(
            anchors=[
                ImportedItem(name="Standup", start=_time(9, 0), duration_minutes=15)
            ],
            drafts=[ImportedItem(name="Call dentist")],
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert len(seen_calls) == 1
    assert document["anchors"][0]["name"] == "Standup"
    assert document["anchors"][0]["source"] == "icloud"
    assert document["drafts"][0]["name"] == "Call dentist"
    assert document["drafts"][0]["source"] == "icloud"


def test_dropped_icloud_draft_stays_dropped_through_undo_but_returns_on_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem

    _write_defaults(tmp_path)
    call_count = 0

    def fake_import(data_dir, plan_date, *, existing_anchors):
        nonlocal call_count
        call_count += 1
        return ClassifiedIcloudItems(
            anchors=[], drafts=[ImportedItem(name="Call dentist")]
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    seeded = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    draft_id = seeded["drafts"][0]["id"]
    dropped = drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, now=datetime(2026, 8, 10, 22, 0))
    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert dropped["drafts"] == []
    assert undone["drafts"] == [seeded["drafts"][0]]

    redone = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    assert redone["drafts"] == []

    reset = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    assert [draft["name"] for draft in reset["drafts"]] == ["Call dentist"]
    assert reset["drafts"][0]["source"] == "icloud"
    assert call_count == 2

    undone_reset = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    assert undone_reset["drafts"] == []


def test_imported_draft_note_shows_in_session_and_becomes_todo_note_on_promotion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            anchors=[],
            drafts=[ImportedItem(name="Call dentist", note="555-1234")],
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    seeded = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    draft = seeded["drafts"][0]
    assert draft["note"] == "555-1234"

    promoted = promote_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft["id"], kind="todo", now=datetime(2026, 8, 10, 22, 0)
    )
    assert promoted["todos"][0]["note"] == "555-1234"


def test_imported_draft_with_a_name_time_ships_stripped_name_and_suggested_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            anchors=[],
            drafts=[ImportedItem(name="Tutoring 16:30")],
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    seeded = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    draft = seeded["drafts"][0]
    assert draft["name"] == "Tutoring 16:30"
    assert draft["stripped_name"] == "Tutoring"
    assert draft["suggested_start"] == "16:30"


def test_draft_with_a_name_range_ships_suggested_end(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30-18:00",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["name"] == "Tutoring 16:30-18:00"
    assert draft["stripped_name"] == "Tutoring"
    assert draft["suggested_start"] == "16:30"
    assert draft["suggested_end"] == "18:00"


def test_hand_added_draft_with_a_name_time_gets_the_same_treatment_as_imported(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym 6pm",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["name"] == "Gym 6pm"
    assert draft["stripped_name"] == "Gym"
    assert draft["suggested_start"] == "18:00"


def test_draft_with_no_time_in_name_ships_no_suggestion_and_is_left_alone(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Pick up prescription",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["name"] == "Pick up prescription"
    assert draft["stripped_name"] == "Pick up prescription"
    assert draft["suggested_start"] is None


def test_draft_with_a_start_defaults_to_anchor(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["default_kind"] == "anchor"


def test_draft_with_a_range_defaults_to_anchor(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30-18:00",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["default_kind"] == "anchor"


def test_draft_with_duration_only_defaults_to_flex(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym 45m",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["default_kind"] == "flex"
    assert draft["suggested_duration_minutes"] == 45
    assert draft["suggested_start"] is None


def test_draft_with_nothing_detected_defaults_to_flex(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Pick up prescription",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["default_kind"] == "flex"


def test_draft_with_duration_alongside_start_ships_both_suggestions(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30 (90 min)",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["name"] == "Tutoring 16:30 (90 min)"
    assert draft["stripped_name"] == "Tutoring"
    assert draft["suggested_start"] == "16:30"
    assert draft["suggested_duration_minutes"] == 90


def test_draft_with_duration_only_ships_duration_and_no_start(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym 45m",
        now=datetime(2026, 8, 10, 22, 0),
    )
    draft = view["drafts"][0]
    assert draft["name"] == "Gym 45m"
    assert draft["stripped_name"] == "Gym"
    assert draft["suggested_start"] is None
    assert draft["suggested_duration_minutes"] == 45


def test_suggested_start_clashing_with_an_anchor_is_withheld_with_a_caption(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring",
        start="16:00",
        duration_minutes=60,
        now=now,
    )
    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30",
        now=now,
    )
    draft = view["drafts"][-1]
    assert draft["stripped_name"] == "Tutoring"
    assert draft["suggested_start"] is None

    tutoring_anchor = Anchor(name="Tutoring", start=parse_clock("16:00"), duration=timedelta(minutes=60))
    candidate = Anchor(name="Tutoring", start=parse_clock("16:30"), duration=timedelta(minutes=30))
    expected_caption = describe_blocker(
        AnchorOverlapBlocker(first=candidate, second=tutoring_anchor)
    )
    assert draft["clash_caption"] == expected_caption
    assert "Tutoring" in draft["clash_caption"]
    assert "16:00" in draft["clash_caption"] and "17:00" in draft["clash_caption"]


def test_clash_span_uses_a_parsed_ranges_real_length_not_the_default(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Curfew check-in",
        start="23:15",
        duration_minutes=15,
        now=now,
    )
    # A 30-minute test would miss this: 22:00 + 30min ends at 22:30, well
    # before the 23:15 Anchor. Only the range's real 90-minute length (ending
    # 23:30) actually overlaps it.
    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Party 22:00-23:30",
        now=now,
    )
    draft = view["drafts"][-1]
    assert draft["suggested_start"] is None
    assert draft["clash_caption"] is not None


def test_clash_span_defaults_to_thirty_minutes_with_no_parsed_length(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Standup",
        start="16:45",
        duration_minutes=15,
        now=now,
    )
    # A bare start with nothing else parsed is tested as 30 minutes: 16:30
    # to 17:00 overlaps the 16:45-17:00 Anchor even though a naive point
    # check at 16:30 alone would not.
    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30",
        now=now,
    )
    draft = view["drafts"][-1]
    assert draft["suggested_start"] is None
    assert draft["clash_caption"] is not None


def test_a_placed_flex_does_not_suppress_a_clashing_looking_suggestion(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    flex_view = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Reading",
        duration_minutes=60,
        now=now,
    )
    flex_id = flex_view["flexes"][0]["id"]
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, start="16:30", now=now)

    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30",
        now=now,
    )
    draft = view["drafts"][-1]
    assert draft["suggested_start"] == "16:30"
    assert "clash_caption" not in draft


def test_non_clashing_suggestion_is_prefilled_with_no_caption(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=60,
        now=now,
    )
    view = add_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tutoring 16:30",
        now=now,
    )
    draft = view["drafts"][-1]
    assert draft["suggested_start"] == "16:30"
    assert "clash_caption" not in draft


def test_unfinished_session_resumes_with_its_own_bounds(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    saved = {
        "plan_date": "2026-08-11",
        "bounds": {"wake": "07:15", "sleep": "22:00"},
        "template_offer": "declined",
        "drafts": [{"id": "d1", "name": "Call dentist"}],
        "anchors": [],
        "flexes": [],
        "undo": {"past": [{"plan_date": "2026-08-11"}], "future": []},
    }
    _write_session(tmp_path, saved)

    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert document == {**saved, "todos": []}
    assert document["bounds"] != {"wake": "06:30", "sleep": "23:00"}


def test_rolled_plan_date_replaces_session_with_blank_and_empty_undo(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "07:15", "sleep": "22:00"},
            "template_offer": "accepted",
            "drafts": [{"id": "d1", "name": "Call dentist"}],
            "anchors": [
                {
                    "id": "a1",
                    "name": "Gym",
                    "start": "18:00",
                    "duration_minutes": 90,
                    "checklist": "gym-bag",
                }
            ],
            "flexes": [
                {
                    "id": "f1",
                    "name": "Walk",
                    "duration_minutes": 30,
                    "start": None,
                    "checklist": None,
                }
            ],
            "undo": {"past": [{"plan_date": "2026-08-11"}], "future": []},
        },
    )

    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 16, 22, 0))
    flushed = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))

    blank = {
        "plan_date": "2026-08-17",
        "bounds": {"wake": "06:30", "sleep": "23:00"},
        "template_offer": "pending",
        "drafts": [],
        "anchors": [],
        "flexes": [],
        "todos": [],
        "undo": {"past": [], "future": []},
        "icloud_seen": [],
    }
    assert document == blank
    assert flushed == blank


def test_blank_session_plan_date_follows_wake_based_rule(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    pre_wake = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 12, 0, 30))
    after_wake = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 12, 8, 0))

    assert pre_wake["plan_date"] == "2026-08-12"
    assert after_wake["plan_date"] == "2026-08-13"



def test_session_view_omits_undo_stacks_and_reports_flags(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert "undo" not in view
    assert view["can_undo"] is False
    assert view["can_redo"] is False
    assert view["blockers"] == []
    assert view["plan_date"] == "2026-08-11"
    assert view["plan_date_label"] == "Tuesday, 11 August 2026"
    assert view["bounds"] == {"wake": "06:30", "sleep": "23:00"}
    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is False
    assert view["drafts"] == []
    assert view["anchors"] == []
    assert view["flexes"] == []
    assert view["gaps"] == [
        {"start": "06:30", "end": "23:00", "duration_minutes": 990}
    ]
    assert view["weather_name"] is None
    assert view["weather_one_liner"] is None
    assert view["checklists"] == []
    assert view["conflicts"] == []


def test_session_view_reports_structured_conflicts_for_rail_items_only(
    tmp_path: Path,
) -> None:
    """Overlap, out-of-bounds and doesn't-fit are structured with ids; an
    unplaced Flex and an unfinished Draft are not conflicts at all (their
    own column already says they need attention)."""

    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "pending",
            "drafts": [{"id": "draft-1", "name": "Call dentist"}],
            "anchors": [
                {"id": "gym", "name": "Gym", "start": "07:00", "duration_minutes": 60},
                {"id": "call", "name": "Call", "start": "07:30", "duration_minutes": 30},
                {"id": "late", "name": "Late film", "start": "22:30", "duration_minutes": 90},
            ],
            "flexes": [
                {
                    "id": "deep-work",
                    "name": "Deep work",
                    "start": "20:00",
                    "duration_minutes": 300,
                },
                {"id": "sauna", "name": "Sauna", "duration_minutes": 30},
            ],
            "undo": {"past": [], "future": []},
        },
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    by_kind = {entry["kind"]: entry for entry in view["conflicts"]}
    assert by_kind["anchor_overlap"]["item_ids"] == ["gym", "call"]
    assert "Gym" in by_kind["anchor_overlap"]["message"]
    assert by_kind["anchor_out_of_bounds"]["item_ids"] == ["late"]
    assert "Late film" in by_kind["anchor_out_of_bounds"]["message"]
    assert by_kind["flex_does_not_fit"]["item_ids"] == ["deep-work"]
    assert "Deep work" in by_kind["flex_does_not_fit"]["message"]
    assert {entry["kind"] for entry in view["conflicts"]} == {
        "anchor_overlap",
        "anchor_out_of_bounds",
        "flex_does_not_fit",
    }
    assert all(
        "sauna" not in entry["item_ids"] and "draft-1" not in entry["item_ids"]
        for entry in view["conflicts"]
    )


def test_session_view_reports_every_blocker_as_a_structured_entry(
    tmp_path: Path,
) -> None:
    """Unlike `conflicts` (rail-only, for the amber pre-Submit marks), every
    blocker that can hold up Submit -- including an unfinished Draft and an
    unplaced Flex -- comes back as a structured entry with ids, for the
    lasting list shown after a blocked Submit."""

    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "pending",
            "drafts": [{"id": "draft-1", "name": "Call dentist"}],
            "anchors": [
                {"id": "gym", "name": "Gym", "start": "07:00", "duration_minutes": 60},
                {"id": "call", "name": "Call", "start": "07:30", "duration_minutes": 30},
            ],
            "flexes": [{"id": "sauna", "name": "Sauna", "duration_minutes": 30}],
            "undo": {"past": [], "future": []},
        },
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    by_kind = {entry["kind"]: entry for entry in view["blocker_entries"]}
    assert by_kind["anchor_overlap"]["item_ids"] == ["gym", "call"]
    assert by_kind["draft_unfinished"]["item_ids"] == ["draft-1"]
    assert "Drop it" in by_kind["draft_unfinished"]["message"]
    assert by_kind["flex_unplaced"]["item_ids"] == ["sauna"]
    assert {entry["kind"] for entry in view["blocker_entries"]} == {
        "anchor_overlap",
        "draft_unfinished",
        "flex_unplaced",
    }


def test_submit_of_blank_session_writes_plan_html(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert path == tmp_path / "Desktop" / PLAN_FILENAME
    content = path.read_text(encoding="utf-8")
    assert "Tuesday, 11 August 2026" in content
    assert "Wake 06:30" in content
    assert "Sleep 23:00" in content


def test_submit_refuses_when_a_draft_remains(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "session.json").write_text(
        json.dumps(
            {
                "plan_date": "2026-08-11",
                "bounds": {"wake": "06:30", "sleep": "23:00"},
                "template_offer": "pending",
                "drafts": [{"id": "d1", "name": "Call dentist"}],
                "anchors": [],
                "flexes": [],
                "undo": {"past": [], "future": []},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(PlanBlockedError):
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert not (tmp_path / "Desktop" / PLAN_FILENAME).exists()


def test_session_view_shows_weather_name_and_one_liner(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "weather.toml").write_text(
        'name = "Warsaw"\nlatitude = 52.23\nlongitude = 21.01\n',
        encoding="utf-8",
    )
    payload = {
        "daily": {
            "time": ["2026-08-11"],
            "temperature_2m_min": [18.0],
            "temperature_2m_max": [24.0],
            "weathercode": [2],
        }
    }

    def fake_opener(_request):
        return BytesIO(json.dumps(payload).encode("utf-8"))

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0), opener=fake_opener
    )
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["weather_name"] == "Warsaw"
    assert view["weather_one_liner"] == "18° / 24° · partly cloudy"
    assert "52.23" not in str(view)
    assert "21.01" not in str(view)
    assert "weather" in document
    assert document["weather"]["location_name"] == "Warsaw"
    assert "weather_name" not in document
    assert "weather_one_liner" not in document


def test_submit_session_falls_back_to_cached_weather_on_timeout(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "weather.toml").write_text(
        'name = "Warsaw"\nlatitude = 52.23\nlongitude = 21.01\n',
        encoding="utf-8",
    )
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    document["weather"] = {
        "location_name": "Warsaw",
        "low_c": 18,
        "high_c": 24,
        "weather_code": 2,
        "condition": "partly cloudy",
        "emoji": "⛅",
        "summary": "Warsaw · 18° / 24° · ⛅ partly cloudy",
        "hourly": [],
    }
    save_session(tmp_path, document)

    def timed_out_opener(_request):
        raise TimeoutError("slow")

    path = submit_session(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        now=datetime(2026, 8, 10, 22, 0),
        opener=timed_out_opener,
    )
    content = path.read_text(encoding="utf-8")

    assert path.exists()
    assert (
        '<div class="plan-weather"><span class="weather-summary">Warsaw · 18° / 24° · ⛅ partly cloudy</span></div>'
        in content
    )


def test_session_view_keeps_weather_name_when_fetch_fails(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "weather.toml").write_text(
        'name = "Warsaw"\nlatitude = 52.23\nlongitude = 21.01\n',
        encoding="utf-8",
    )

    def failing_opener(_request):
        raise URLError("offline")

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0), opener=failing_opener
    )

    assert view["weather_name"] == "Warsaw"
    assert view["weather_one_liner"] is None


def test_session_view_omits_coordinates_when_weather_has_no_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "weather.toml").write_text(
        "latitude = 52.23\nlongitude = 21.01\n",
        encoding="utf-8",
    )
    payload = {
        "daily": {
            "time": ["2026-08-11"],
            "temperature_2m_min": [16.0],
            "temperature_2m_max": [22.0],
            "weathercode": [0],
        }
    }

    def fake_opener(_request):
        return BytesIO(json.dumps(payload).encode("utf-8"))

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0), opener=fake_opener
    )

    assert view["weather_name"] is None
    assert view["weather_one_liner"] == "16° / 22° · clear"
    assert "52.23" not in str(view)
    assert "21.01" not in str(view)


def test_submit_writes_weather_summary_pill_with_location_name(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "weather.toml").write_text(
        'name = "Warsaw"\nlatitude = 52.23\nlongitude = 21.01\n',
        encoding="utf-8",
    )
    payload = {
        "daily": {
            "time": ["2026-08-11"],
            "temperature_2m_min": [18.0],
            "temperature_2m_max": [24.0],
            "weathercode": [2],
        }
    }

    def fake_opener(_request):
        return BytesIO(json.dumps(payload).encode("utf-8"))

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0), opener=fake_opener
    )
    content = path.read_text(encoding="utf-8")

    assert (
        '<div class="plan-weather"><span class="weather-summary">Warsaw · 18° / 24° · ⛅ partly cloudy</span></div>'
        in content
    )
    assert "Warsaw" in content
    assert "52.23" not in content


def test_submit_writes_plan_when_weather_fetch_times_out(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    (tmp_path / "data" / "weather.toml").write_text(
        'name = "Warsaw"\nlatitude = 52.23\nlongitude = 21.01\n',
        encoding="utf-8",
    )

    def timed_out_opener(_request):
        raise TimeoutError("slow")

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0), opener=timed_out_opener
    )
    content = path.read_text(encoding="utf-8")

    assert path.exists()
    assert "Tuesday, 11 August 2026" in content
    assert '<div class="plan-weather">' not in content
    assert "Warsaw" not in content


def test_reset_blanks_session_for_the_same_plan_date(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "07:15", "sleep": "22:00"},
            "template_offer": "declined",
            "drafts": [{"id": "d1", "name": "Call dentist"}],
            "anchors": [
                {
                    "id": "a1",
                    "name": "Gym",
                    "start": "18:00",
                    "duration_minutes": 90,
                    "checklist": "gym-bag",
                }
            ],
            "flexes": [
                {
                    "id": "f1",
                    "name": "Walk",
                    "duration_minutes": 30,
                    "start": None,
                    "checklist": None,
                }
            ],
            "undo": {"past": [{"plan_date": "2026-08-11"}], "future": []},
        },
    )

    view = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    flushed = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))

    assert flushed["plan_date"] == "2026-08-11"
    assert flushed["bounds"] == {"wake": "06:30", "sleep": "23:00"}
    assert flushed["template_offer"] == "pending"
    assert flushed["drafts"] == []
    assert flushed["anchors"] == []
    assert flushed["flexes"] == []
    assert flushed["undo"]["future"] == []
    assert "undo" not in flushed["undo"]["past"][-1]
    assert flushed["undo"]["past"][-1]["drafts"] == [
        {"id": "d1", "name": "Call dentist"}
    ]
    assert view["plan_date"] == "2026-08-11"
    assert view["bounds"] == {"wake": "06:30", "sleep": "23:00"}
    assert view["template_offer"] == "pending"
    assert view["drafts"] == []
    assert view["anchors"] == []
    assert view["flexes"] == []
    assert view["can_undo"] is True
    assert view["can_redo"] is False
    assert "undo" not in view


def test_reset_does_not_delete_plan_html(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    plan_path = tmp_path / "Desktop" / PLAN_FILENAME
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(
        '<html><head><meta name="tomorrow-plan" content="2026-08-11"></head>'
        "<body>existing plan</body></html>",
        encoding="utf-8",
    )
    existing_plan_html = plan_path.read_text(encoding="utf-8")
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "07:15", "sleep": "22:00"},
            "template_offer": "pending",
            "drafts": [{"id": "d1", "name": "Call dentist"}],
            "anchors": [],
            "flexes": [],
            "undo": {"past": [], "future": []},
        },
    )

    reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert plan_path.read_text(encoding="utf-8") == existing_plan_html


def test_submit_does_not_end_session_or_blank_it(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    saved = {
        "plan_date": "2026-08-11",
        "bounds": {"wake": "07:15", "sleep": "22:00"},
        "template_offer": "declined",
        "drafts": [],
        "anchors": [],
        "flexes": [],
        "undo": {"past": [{"plan_date": "2026-08-11"}], "future": []},
    }
    _write_session(tmp_path, saved)

    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    resumed = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert plan_path.exists()
    assert resumed == {**saved, "todos": []}
    assert resumed["bounds"]["wake"] == "07:15"
    assert resumed["template_offer"] == "declined"
    assert resumed["undo"]["past"] == [{"plan_date": "2026-08-11"}]


def test_later_submit_overwrites_the_same_desktop_file(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "pending",
            "drafts": [],
            "anchors": [],
            "flexes": [],
            "undo": {"past": [], "future": []},
        },
    )
    first = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "07:15", "sleep": "22:00"},
            "template_offer": "pending",
            "drafts": [],
            "anchors": [],
            "flexes": [],
            "undo": {"past": [], "future": []},
        },
    )

    second = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    content = second.read_text(encoding="utf-8")

    assert second == first
    assert [entry.name for entry in second.parent.iterdir()] == [PLAN_FILENAME]
    assert "Wake 07:15" in content
    assert "Sleep 22:00" in content
    assert "Wake 06:30" not in content


def _write_marked_plan(output_dir: Path, plan_date: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / PLAN_FILENAME
    path.write_text(
        f'<html><head><meta name="tomorrow-plan" content="{plan_date}"></head>'
        f"<body>{plan_date}</body></html>",
        encoding="utf-8",
    )
    return path


def test_a_stale_plan_is_deleted_at_session_start(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    output_dir = tmp_path / "Desktop"
    plan_path = _write_marked_plan(output_dir, "2026-08-10")

    load_session(tmp_path, output_dir=output_dir, now=datetime(2026, 8, 16, 22, 0))

    assert not plan_path.exists()


def test_a_current_plan_is_kept_at_session_start(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    output_dir = tmp_path / "Desktop"
    plan_path = _write_marked_plan(output_dir, "2026-08-16")

    load_session(tmp_path, output_dir=output_dir, now=datetime(2026, 8, 16, 22, 0))

    assert plan_path.exists()


def test_adding_an_anchor_mints_an_id_and_flushes_the_session_file(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=90,
        now=datetime(2026, 8, 10, 22, 0),
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert len(document["anchors"]) == 1
    anchor = document["anchors"][0]
    assert anchor["name"] == "Gym"
    assert anchor["start"] == "18:00"
    assert anchor["duration_minutes"] == 90
    assert isinstance(anchor["id"], str) and anchor["id"]
    assert _without_kind(view["anchors"]) == document["anchors"]
    assert view["blockers"] == []
    assert "undo" not in view
    assert view["can_undo"] is True


def test_overlapping_anchors_show_the_same_blockers_as_finalize_plan(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    view = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Dinner", start="18:30", duration_minutes=60, now=now
    )

    gym = Anchor(
        name="Gym", start=parse_clock("18:00"), duration=timedelta(minutes=90)
    )
    dinner = Anchor(
        name="Dinner", start=parse_clock("18:30"), duration=timedelta(minutes=60)
    )
    expected = finalize_plan(
        bounds=DayBounds(wake="06:30", sleep="23:00"),
        drafts=[],
        anchors=[gym, dinner],
    )

    assert view["blockers"] == [
        describe_blocker(blocker) for blocker in expected.blockers
    ]
    assert view["blockers"]


def test_editing_an_anchor_updates_name_clock_and_duration_and_flushes(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    item_id = added["anchors"][0]["id"]

    view = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=item_id,
        name="Weights",
        start="19:00",
        duration_minutes=60,
        now=now,
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"] == [
        {
            "id": item_id,
            "name": "Weights",
            "start": "19:00",
            "duration_minutes": 60,
            "checklist": None,
            "checklist_items": [],
        }
    ]
    assert _without_kind(view["anchors"]) == document["anchors"]
    assert view["blockers"] == []


def test_an_anchor_is_removed_by_editing_it_away(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    item_id = added["anchors"][0]["id"]

    view = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, remove=True, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"] == []
    assert view["anchors"] == []
    assert view["blockers"] == []


def test_changing_session_bounds_flushes_and_does_not_rewrite_defaults(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="22:00", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )
    defaults_text = (tmp_path / "data" / "defaults.toml").read_text(encoding="utf-8")

    assert document["bounds"] == {"wake": "07:00", "sleep": "22:00"}
    assert view["bounds"] == document["bounds"]
    assert 'wake = "06:30"' in defaults_text
    assert 'sleep = "23:00"' in defaults_text


def test_gaps_update_when_bounds_change(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )

    assert added["gaps"] == [
        {"start": "06:30", "end": "18:00", "duration_minutes": 690},
        {"start": "19:30", "end": "23:00", "duration_minutes": 210},
    ]

    tightened = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="20:00", now=now)

    assert tightened["gaps"] == [
        {"start": "06:30", "end": "18:00", "duration_minutes": 690},
        {"start": "19:30", "end": "20:00", "duration_minutes": 30},
    ]


def test_gaps_span_midnight_when_sleep_is_before_wake(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="01:00", now=now)

    view = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Dinner", start="19:00", duration_minutes=60, now=now
    )

    assert view["bounds"] == {
        "wake": "07:00",
        "sleep": "01:00",
        "sleep_is_next_day": True,
    }
    assert view["gaps"] == [
        {"start": "07:00", "end": "19:00", "duration_minutes": 720},
        {
            "start": "20:00",
            "end": "01:00",
            "duration_minutes": 300,
            "end_is_next_day": True,
        },
    ]


def test_flex_placed_in_gap_after_midnight_is_not_a_blocker(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="01:00", now=now)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Read", duration_minutes=30, now=now)
    flex_id = added["flexes"][0]["id"]

    view = place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, start="00:15", now=now)

    assert view["blockers"] == []


def test_submit_blocks_when_wake_equals_sleep(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="07:00", now=now)

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="07:00", now=now)

    assert view["blockers"] == [
        "Wake and sleep are both 07:00, leaving a zero-length day."
    ]
    with pytest.raises(PlanBlockedError):
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)


def test_anchor_at_wake_shifts_to_new_wake_on_wake_edit(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    assert stretch["start"] == "09:00"
    assert stretch["duration_minutes"] == 15


def test_anchor_after_wake_keeps_offset_on_wake_edit(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:30", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    assert stretch["start"] == "09:30"
    assert stretch["duration_minutes"] == 15


def test_editing_wake_with_no_anchors_is_a_no_op(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    assert view["anchors"] == []
    assert view["bounds"]["wake"] == "09:00"


def test_only_earliest_anchor_shifts_with_wake(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    gym = next(a for a in view["anchors"] if a["name"] == "Gym")
    assert stretch["start"] == "09:00"
    assert gym["start"] == "18:00"


def test_tied_earliest_anchors_resolve_by_list_order(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="First", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Second", start="06:00", duration_minutes=20, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    first = next(a for a in view["anchors"] if a["name"] == "First")
    second = next(a for a in view["anchors"] if a["name"] == "Second")
    assert first["start"] == "09:00"
    assert second["start"] == "06:00"


def test_wake_anchor_shift_is_persisted_on_fresh_read(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    stretch = next(a for a in document["anchors"] if a["name"] == "Stretch")
    assert stretch["start"] == "09:00"


def test_anchor_at_sleep_shifts_to_new_sleep_on_sleep_edit(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:30", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="23:00", now=now)

    wind_down = next(a for a in view["anchors"] if a["name"] == "Wind-down")
    assert wind_down["start"] == "22:45"
    assert wind_down["duration_minutes"] == 15


def test_anchor_before_sleep_keeps_offset_on_sleep_edit(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:30", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:00", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="23:00", now=now)

    wind_down = next(a for a in view["anchors"] if a["name"] == "Wind-down")
    assert wind_down["start"] == "22:00"
    assert wind_down["duration_minutes"] == 15


def test_wake_and_sleep_anchors_shift_independently_in_one_edit(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="23:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    wind_down = next(a for a in view["anchors"] if a["name"] == "Wind-down")
    assert stretch["start"] == "07:00"
    assert wind_down["start"] == "22:45"


def test_bounds_edit_repairs_anchors_but_never_moves_a_placed_flex(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(
        tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now
    )
    early_anchor = add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Early anchor", start="05:30", duration_minutes=30, now=now
    )["anchors"][-1]["id"]
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Inside", start="10:00", duration_minutes=30, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Late anchor", start="21:30", duration_minutes=60, now=now
    )
    early_flex = add_flex(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Early flex", duration_minutes=30, now=now
    )["flexes"][-1]["id"]
    place_flex(
        tmp_path, output_dir=tmp_path / "Desktop", item_id=early_flex, start="11:00", now=now
    )
    late_flex = add_flex(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Late flex", duration_minutes=30, now=now
    )["flexes"][-1]["id"]
    place_flex(
        tmp_path, output_dir=tmp_path / "Desktop", item_id=late_flex, start="20:00", now=now
    )
    unplaced = add_flex(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Unplaced", duration_minutes=45, now=now
    )["flexes"][-1]["id"]

    view = edit_bounds(
        tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="21:00", now=now
    )

    assert next(item for item in view["anchors"] if item["id"] == early_anchor)["start"] == "07:00"
    assert next(item for item in view["anchors"] if item["name"] == "Inside")["start"] == "10:00"
    assert next(item for item in view["anchors"] if item["name"] == "Late anchor")["start"] == "20:00"
    # Issue #179, Fit rule: changing day bounds never moves or unplaces a Flex.
    assert next(item for item in view["flexes"] if item["id"] == early_flex)["start"] == "11:00"
    assert next(item for item in view["flexes"] if item["id"] == late_flex)["start"] == "20:00"
    assert next(item for item in view["flexes"] if item["id"] == unplaced)["start"] is None


def test_bounds_edit_rejects_activity_crossing_both_final_bounds_atomically(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="Long event", start="05:00", duration_minutes=1200, now=now
    )
    before = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))

    with pytest.raises(ValueError, match="crosses both final day bounds"):
        edit_bounds(
            tmp_path, output_dir=tmp_path / "Desktop",
            wake="07:00", sleep="21:00", now=now
        )

    after = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))
    assert after["bounds"] == before["bounds"]
    assert after["anchors"] == before["anchors"]
    assert after["anchors"][0]["id"] == added["anchors"][0]["id"]


def test_sleep_only_edit_leaves_wake_anchor_untouched(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="23:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    wind_down = next(a for a in view["anchors"] if a["name"] == "Wind-down")
    assert stretch["start"] == "06:00"
    assert wind_down["start"] == "22:45"


def test_wake_only_edit_leaves_sleep_anchor_untouched(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    wind_down = next(a for a in view["anchors"] if a["name"] == "Wind-down")
    assert stretch["start"] == "07:00"
    assert wind_down["start"] == "21:45"


def test_lone_anchor_both_wake_and_sleep_anchored_takes_wake_shift_only(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Only", start="06:00", duration_minutes=15, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", sleep="23:00", now=now)

    only = next(a for a in view["anchors"] if a["name"] == "Only")
    assert only["start"] == "07:00"


def test_tied_latest_anchors_resolve_by_list_order(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="First", start="21:30", duration_minutes=30, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Second", start="21:00", duration_minutes=60, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="23:00", now=now)

    first = next(a for a in view["anchors"] if a["name"] == "First")
    second = next(a for a in view["anchors"] if a["name"] == "Second")
    assert first["start"] == "22:30"
    assert second["start"] == "21:00"


def test_anchor_outside_new_bounds_is_a_live_blocker(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now)

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="18:30", now=now)
    gym = Anchor(
        name="Gym", start=parse_clock("18:00"), duration=timedelta(minutes=90)
    )
    expected = finalize_plan(
        bounds=DayBounds(wake="06:30", sleep="18:30"),
        drafts=[],
        anchors=[gym],
    )

    assert view["blockers"] == [
        describe_blocker(blocker) for blocker in expected.blockers
    ]
    assert view["blockers"]


def test_flex_that_no_longer_fits_after_bounds_shrink_stays_as_overflow(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Read", duration_minutes=60, now=now
    )
    flex_id = added["flexes"][0]["id"]
    placed = place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, start="21:00", now=now
    )
    assert placed["blockers"] == []

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="21:30", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    read = Flex(name="Read", duration=timedelta(minutes=60), start=parse_clock("21:00"))
    expected = finalize_plan(
        bounds=DayBounds(wake="06:30", sleep="21:30"),
        drafts=[],
        anchors=[],
        flexes=[read],
    )

    assert not expected.ok
    assert view["blockers"] == [
        describe_blocker(blocker) for blocker in expected.blockers
    ]
    assert view["blockers"]

    # The Flex is retained in the stored document rather than dropped.
    assert document["flexes"] == [
        {
            "id": flex_id,
            "name": "Read",
            "duration_minutes": 60,
            "start": "21:00",
            "checklist": None,
            "checklist_items": [],
        }
    ]
    assert _without_kind(view["flexes"]) == document["flexes"]

    with pytest.raises(PlanBlockedError) as excinfo:
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert any(
        describe_blocker(blocker) == "Flex 'Read' (21:00–22:00) does not fit in its Gap."
        for blocker in excinfo.value.blockers
    )


def test_no_flex_is_silently_omitted_from_finalized_output(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    fits = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", duration_minutes=15, now=now
    )
    fits_id = fits["flexes"][0]["id"]
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=fits_id, start="07:00", now=now)

    overflow = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Read", duration_minutes=60, now=now
    )
    overflow_id = next(
        item["id"] for item in overflow["flexes"] if item["name"] == "Read"
    )
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=overflow_id, start="21:00", now=now)

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="21:30", now=now)

    # Both Flexes remain in the document: one placeable, one overflowing.
    stored_names = {item["name"] for item in view["flexes"]}
    assert stored_names == {"Stretch", "Read"}

    stretch = Flex(name="Stretch", duration=timedelta(minutes=15), start=parse_clock("07:00"))
    read = Flex(name="Read", duration=timedelta(minutes=60), start=parse_clock("21:00"))
    expected = finalize_plan(
        bounds=DayBounds(wake="06:30", sleep="21:30"),
        drafts=[],
        anchors=[],
        flexes=[stretch, read],
    )

    assert any(
        isinstance(blocker, FlexDoesNotFitBlocker) and blocker.flex.name == "Read"
        for blocker in expected.blockers
    )
    assert view["blockers"] == [
        describe_blocker(blocker) for blocker in expected.blockers
    ]


def test_submit_of_clean_session_with_anchors_writes_plan_html(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now)

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    content = path.read_text(encoding="utf-8")

    assert path == tmp_path / "Desktop" / PLAN_FILENAME
    assert "Gym" in content
    assert "18:00" in content
    assert "19:30" in content
    assert 'class="block anchor"' in content


def test_submit_refuses_while_anchor_blockers_remain(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now)
    add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Dinner", start="18:30", duration_minutes=60, now=now)

    with pytest.raises(PlanBlockedError):
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert not (tmp_path / "Desktop" / PLAN_FILENAME).exists()


def test_adding_flex_mints_an_id_stays_unplaced_and_flushes(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_flex(tmp_path, output_dir=tmp_path / "Desktop",
        name="Walk",
        duration_minutes=30,
        now=datetime(2026, 8, 10, 22, 0),
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert len(document["flexes"]) == 1
    flex = document["flexes"][0]
    assert flex["name"] == "Walk"
    assert flex["duration_minutes"] == 30
    assert flex["start"] is None
    assert flex["checklist"] is None
    assert isinstance(flex["id"], str) and flex["id"]
    assert _without_kind(view["flexes"]) == document["flexes"]
    assert "undo" not in view
    assert view["can_undo"] is True


def test_unplaced_flex_shows_the_same_blocker_as_finalize_plan(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_flex(tmp_path, output_dir=tmp_path / "Desktop",
        name="Walk",
        duration_minutes=30,
        now=datetime(2026, 8, 10, 22, 0),
    )
    expected = finalize_plan(
        bounds=DayBounds(wake="06:30", sleep="23:00"),
        drafts=[],
        anchors=[],
        flexes=[Flex(name="Walk", duration=timedelta(minutes=30))],
    )

    assert view["blockers"] == [
        describe_blocker(blocker) for blocker in expected.blockers
    ]
    assert view["blockers"]


def test_placing_flex_into_a_gap_flushes_and_clears_the_unplaced_blocker(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    item_id = added["flexes"][0]["id"]

    view = place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="07:15", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["flexes"] == [
        {
            "id": item_id,
            "name": "Walk",
            "duration_minutes": 30,
            "start": "07:15",
            "checklist": None,
            "checklist_items": [],
        }
    ]
    assert _without_kind(view["flexes"]) == document["flexes"]
    assert view["blockers"] == []


def test_placing_a_flex_that_does_not_fit_is_refused_and_changes_nothing(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Deep work", duration_minutes=90, now=now)
    item_id = added["flexes"][0]["id"]
    before = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))

    with pytest.raises(FlexDoesNotFitError) as excinfo:
        place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="22:00", now=now)

    assert str(excinfo.value) == "'Deep work' would run past sleep (23:00)."
    assert excinfo.value.next_free_start == "06:30"
    after = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))
    assert after == before


def test_changing_duration_is_refused_when_it_no_longer_fits(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Deep work", duration_minutes=30, now=now)
    item_id = added["flexes"][0]["id"]
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="22:00", now=now)
    before = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))

    with pytest.raises(FlexDoesNotFitError) as excinfo:
        change_flex_duration(
            tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, duration_minutes=90, now=now
        )

    assert str(excinfo.value) == "'Deep work' would run past sleep (23:00)."
    assert excinfo.value.next_free_start == "06:30"
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )
    assert document == before
    assert document["flexes"][0]["duration_minutes"] == 30
    assert document["flexes"][0]["start"] == "22:00"


def test_changing_duration_unplaced_flex_leaves_it_unplaced(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=45, now=now)
    item_id = added["flexes"][0]["id"]

    view = change_flex_duration(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, duration_minutes=20, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["flexes"][0]["duration_minutes"] == 20
    assert document["flexes"][0]["start"] is None
    assert _without_kind(view["flexes"]) == document["flexes"]
    assert view["blockers"]


def test_dropping_flex_removes_it_from_the_session_and_flushes(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    item_id = added["flexes"][0]["id"]

    view = drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["flexes"] == []
    assert view["flexes"] == []
    assert view["blockers"] == []


def test_drop_cannot_vanish_an_anchor(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    anchor_id = added["anchors"][0]["id"]

    with pytest.raises(KeyError):
        drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=anchor_id, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"][0]["id"] == anchor_id
    assert document["anchors"][0]["name"] == "Gym"
    assert len(document["flexes"]) == 1


def test_submit_refuses_while_flex_blockers_remain(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)

    with pytest.raises(PlanBlockedError):
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert not (tmp_path / "Desktop" / PLAN_FILENAME).exists()


def test_submit_of_honestly_placed_flex_writes_plan_html(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=added["flexes"][0]["id"], start="07:15", now=now)

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    content = path.read_text(encoding="utf-8")

    assert path == tmp_path / "Desktop" / PLAN_FILENAME
    assert "Walk" in content
    assert "07:15" in content
    assert 'class="block flex"' in content


def test_dropped_flex_is_absent_from_the_submitted_plan(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=added["flexes"][0]["id"], now=now)

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    content = path.read_text(encoding="utf-8")

    assert "Walk" not in content
    assert "not today" not in content.lower()
    assert "dropped" not in content.lower()


def test_adding_a_draft_mints_an_id_and_flushes_the_session_file(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(tmp_path, output_dir=tmp_path / "Desktop",
        name="Call dentist",
        now=datetime(2026, 8, 10, 22, 0),
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert len(document["drafts"]) == 1
    draft = document["drafts"][0]
    assert draft["name"] == "Call dentist"
    assert list(draft) == ["id", "name"]
    assert isinstance(draft["id"], str) and draft["id"]
    assert view["drafts"] == [
        {
            **document["drafts"][0],
            "stripped_name": "Call dentist",
            "suggested_start": None,
            "suggested_end": None,
            "suggested_duration_minutes": None,
            "default_kind": "flex",
        }
    ]
    assert "undo" not in view
    assert view["can_undo"] is True


def test_leftover_draft_shows_the_same_blocker_as_finalize_plan(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = add_draft(tmp_path, output_dir=tmp_path / "Desktop",
        name="Call dentist",
        now=datetime(2026, 8, 10, 22, 0),
    )
    expected = finalize_plan(
        bounds=DayBounds(wake="06:30", sleep="23:00"),
        drafts=[Draft(name="Call dentist")],
        anchors=[],
    )

    assert view["blockers"] == [
        describe_blocker(blocker) for blocker in expected.blockers
    ]
    assert view["blockers"]


def test_adding_anchor_or_flex_still_works_while_a_draft_is_present(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)

    anchored = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    flexed = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert [draft["name"] for draft in document["drafts"]] == ["Call dentist"]
    assert document["anchors"][0]["name"] == "Gym"
    assert document["flexes"][0]["name"] == "Walk"
    assert _without_kind(anchored["anchors"]) == document["anchors"]
    assert _without_kind(flexed["flexes"]) == document["flexes"]
    assert flexed["blockers"]


def test_dropping_a_draft_removes_it_from_the_session_and_flushes(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    item_id = added["drafts"][0]["id"]

    view = drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["drafts"] == []
    assert view["drafts"] == []
    assert view["blockers"] == []


def test_dropped_draft_is_absent_from_the_submitted_plan(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=added["drafts"][0]["id"], now=now)

    path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    content = path.read_text(encoding="utf-8")

    assert "Call dentist" not in content
    assert "not today" not in content.lower()
    assert "dropped" not in content.lower()


def test_drop_cannot_vanish_an_anchor_via_drop_draft(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    anchor_id = added["anchors"][0]["id"]

    with pytest.raises(KeyError):
        drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=anchor_id, now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"][0]["id"] == anchor_id
    assert len(document["drafts"]) == 1


def test_promoting_a_draft_to_anchor_mints_a_new_id_and_does_not_leak(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="anchor",
        start="09:00",
        duration_minutes=30,
        now=now,
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["drafts"] == []
    assert view["drafts"] == []
    assert len(document["anchors"]) == 1
    anchor = document["anchors"][0]
    assert anchor["name"] == "Call dentist"
    assert anchor["start"] == "09:00"
    assert anchor["duration_minutes"] == 30
    assert anchor["checklist"] is None
    assert isinstance(anchor["id"], str) and anchor["id"]
    assert anchor["id"] != draft_id
    assert draft_id not in json.dumps({"anchors": document["anchors"]})
    assert _without_kind(view["anchors"]) == document["anchors"]
    assert view["blockers"] == []


def test_promoting_a_draft_to_flex_mints_a_new_id_and_stays_unplaced(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="flex",
        duration_minutes=30,
        now=now,
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["drafts"] == []
    assert view["drafts"] == []
    assert len(document["flexes"]) == 1
    flex = document["flexes"][0]
    assert flex["name"] == "Walk"
    assert flex["duration_minutes"] == 30
    assert flex["start"] is None
    assert flex["checklist"] is None
    assert isinstance(flex["id"], str) and flex["id"]
    assert flex["id"] != draft_id
    assert draft_id not in json.dumps({"flexes": document["flexes"]})
    assert _without_kind(view["flexes"]) == document["flexes"]
    assert view["blockers"]


def test_editing_a_draft_renames_it_and_flushes(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    view = edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, name="Call dentist re: crown", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert view["drafts"][0]["name"] == "Call dentist re: crown"
    assert document["drafts"][0]["name"] == "Call dentist re: crown"
    assert document["drafts"][0]["id"] == draft_id


def test_editing_a_draft_trims_whitespace(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    view = edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, name="  Trimmed  ", now=now)

    assert view["drafts"][0]["name"] == "Trimmed"


def test_editing_a_draft_to_blank_name_is_rejected_without_mutating(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]
    before = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    with pytest.raises(ValueError):
        edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, name="   ", now=now)

    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )
    assert document["drafts"][0]["name"] == "Call dentist"
    assert len(document["undo"]["past"]) == len(before["undo"]["past"])


def test_editing_an_unknown_draft_raises_key_error(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)

    with pytest.raises(KeyError):
        edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id="missing", name="New name", now=now)


def test_editing_an_unknown_draft_with_a_blank_name_still_raises_key_error(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)

    with pytest.raises(KeyError):
        edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id="missing", name="   ", now=now)


def test_undo_and_redo_revert_and_reapply_a_draft_rename(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]
    edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, name="Call dentist re: crown", now=now)

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert undone["drafts"][0]["name"] == "Call dentist"

    redone = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert redone["drafts"][0]["name"] == "Call dentist re: crown"


def test_promoting_a_draft_with_a_new_name_carries_the_new_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="anchor",
        start="09:00",
        duration_minutes=30,
        name="Call dentist re: crown",
        now=now,
    )

    assert view["anchors"][0]["name"] == "Call dentist re: crown"


def test_promoting_a_draft_with_a_blank_new_name_is_rejected_without_mutating(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    with pytest.raises(ValueError):
        promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
            item_id=draft_id,
            kind="anchor",
            start="09:00",
            duration_minutes=30,
            name="   ",
            now=now,
        )

    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )
    assert document["drafts"][0]["name"] == "Call dentist"
    assert document["anchors"] == []


def test_promoting_an_icloud_draft_carries_its_source(tmp_path: Path) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem

    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(
            "tomorrow.session.try_import_icloud_items",
            lambda data_dir, plan_date, *, existing_anchors: ClassifiedIcloudItems(
                drafts=[ImportedItem(name="Call dentist")]
            ),
        )
        seeded = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    finally:
        monkeypatch.undo()

    draft_id = seeded["drafts"][0]["id"]
    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="anchor",
        start="09:00",
        duration_minutes=30,
        name="Dentist re: crown",
        now=now,
    )

    assert view["anchors"][0]["source"] == "icloud"
    assert view["anchors"][0]["name"] == "Dentist re: crown"


def test_promoting_a_typed_draft_carries_no_source(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="anchor",
        start="09:00",
        duration_minutes=30,
        now=now,
    )

    assert "source" not in view["anchors"][0]


def test_promoting_a_draft_with_explicit_checklist_attaches_it(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="flex",
        duration_minutes=30,
        checklist="gym-bag",
        now=now,
    )

    assert view["flexes"][0]["checklist"] == "gym-bag"


def test_promoting_a_draft_with_explicit_none_checklist_attaches_nothing(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Gym bag", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="flex",
        duration_minutes=30,
        checklist=None,
        now=now,
    )

    assert view["flexes"][0]["checklist"] is None


def test_promoting_a_draft_with_typed_checklist_rows_keeps_them_as_literal_rows(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Pack for trip", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="flex",
        duration_minutes=30,
        checklist_items=["Passport", "Charger"],
        now=now,
    )

    promoted = view["flexes"][0]
    assert promoted["checklist"] is None
    assert promoted["checklist_items"] == ["Passport", "Charger"]
    assert promoted["checklist_kind"] == "literal"


def test_promoting_a_draft_suggests_checklist_from_renamed_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Errand", now=now)
    draft_id = added["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="flex",
        duration_minutes=30,
        name="Gym bag",
        now=now,
    )

    assert view["flexes"][0]["checklist"] == "gym-bag"


def test_undo_of_rename_during_promote_restores_the_original_draft(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    draft_id = added["drafts"][0]["id"]

    promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft_id,
        kind="anchor",
        start="09:00",
        duration_minutes=30,
        name="Call dentist re: crown",
        now=now,
    )

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert undone["anchors"] == []
    assert undone["drafts"][0]["id"] == draft_id
    assert undone["drafts"][0]["name"] == "Call dentist"


def test_submit_refuses_while_any_draft_remains_after_add(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)

    with pytest.raises(PlanBlockedError):
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert not (tmp_path / "Desktop" / PLAN_FILENAME).exists()


def test_blank_session_offers_weekday_template_when_file_exists(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is True
    assert view["anchors"] == []
    assert view["flexes"] == []
    assert view["drafts"] == []


def test_blank_session_does_not_offer_template_when_weekday_file_is_missing(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is False


def test_accepting_template_copies_anchors_and_unplaced_flex_and_flushes(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["template_offer"] == "accepted"
    assert view["template_offer"] == "accepted"
    assert view["show_template_offer"] is False
    assert document["anchors"] == _without_kind(view["anchors"])
    assert document["flexes"] == _without_kind(view["flexes"])
    assert len(document["anchors"]) == 1
    assert document["anchors"][0]["name"] == "Standup"
    assert document["anchors"][0]["start"] == "07:00"
    assert document["anchors"][0]["duration_minutes"] == 15
    assert document["anchors"][0]["checklist"] == "morning-out"
    assert document["anchors"][0]["id"]
    assert document["flexes"] == [
        {
            "id": document["flexes"][0]["id"],
            "name": "Sauna",
            "duration_minutes": 30,
            "start": None,
            "checklist": "sauna-kit",
        }
    ]
    assert document["flexes"][0]["id"]
    assert document["anchors"][0]["id"] != document["flexes"][0]["id"]
    assert len(document["undo"]["past"]) == 1
    assert document["undo"]["future"] == []
    assert view["can_undo"] is True
    assert "undo" not in view


def test_declining_template_persists_through_an_empty_session(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    declined = decline_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    emptied = drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=added["flexes"][0]["id"], now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert declined["template_offer"] == "declined"
    assert declined["show_template_offer"] is False
    assert declined["can_undo"] is True
    assert "undo" not in declined
    assert emptied["template_offer"] == "declined"
    assert emptied["show_template_offer"] is False
    assert emptied["flexes"] == []
    assert emptied["anchors"] == []
    assert emptied["drafts"] == []
    assert document["template_offer"] == "declined"
    assert len(document["undo"]["past"]) >= 1


def test_template_offer_hides_while_the_session_has_items(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)

    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is False
    assert view["flexes"]
    assert view["session_has_items"] is True


def test_session_has_items_is_false_for_a_source_daily_flex(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "pending",
            "drafts": [],
            "anchors": [],
            "flexes": [{"id": "f1", "name": "Morning Routine", "duration_minutes": 30, "start": None, "source": "daily"}],
            "undo": {"past": [], "future": []},
        },
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["session_has_items"] is False


def test_template_offer_hides_when_a_draft_remains(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "pending",
            "drafts": [{"id": "d1", "name": "Call dentist"}],
            "anchors": [],
            "flexes": [],
            "undo": {"past": [], "future": []},
        },
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is False


def test_offer_uses_this_weekdays_template_file_only(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "wednesday.toml").write_text(
        '[[flex]]\nname = "Wrong day"\nduration = 20\n',
        encoding="utf-8",
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["plan_date"] == "2026-08-11"
    assert view["show_template_offer"] is False


def test_accepting_template_does_not_seed_a_session_that_already_has_items(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)

    view = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["template_offer"] == "pending"
    assert [flex["name"] for flex in document["flexes"]] == ["Walk"]
    assert document["anchors"] == []
    assert view["template_offer"] == "pending"
    assert view["flexes"][0]["id"] == added["flexes"][0]["id"]


def test_reset_returns_template_offer_to_pending_and_offers_again(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    view = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["template_offer"] == "pending"
    assert document["anchors"] == []
    assert document["flexes"] == []
    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is True


def test_accepted_then_empty_session_does_not_look_like_pending(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    seeded = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    for flex in list(seeded["flexes"]):
        drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex["id"], now=now)
    for anchor in list(seeded["anchors"]):
        edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=anchor["id"], remove=True, now=now)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["template_offer"] == "accepted"
    assert document["anchors"] == []
    assert document["flexes"] == []
    assert document["drafts"] == []
    assert view["template_offer"] == "accepted"
    assert view["show_template_offer"] is False


def test_session_view_exposes_checklist_library_names_and_rows(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    # Rows ride along so the session editor can prefill the rows textarea
    # when a Library Checklist is attached or picked from the select.
    assert view["checklists"] == [
        {"id": "gym-bag", "name": "Gym bag", "items": ["Towel", "Lock"]},
        {"id": "sauna-kit", "name": "Sauna kit", "items": ["Towel"]},
    ]


def test_adding_an_anchor_attaches_a_picked_checklist_and_flushes(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)

    view = add_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        name="Standup",
        start="09:00",
        duration_minutes=30,
        checklist="sauna-kit",
        now=datetime(2026, 8, 10, 22, 0),
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"][0]["name"] == "Standup"
    assert document["anchors"][0]["checklist"] == "sauna-kit"
    assert _without_kind(view["anchors"]) == document["anchors"]


def test_adding_an_anchor_attaches_a_name_match_checklist_by_default(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)

    view = add_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=90,
        now=datetime(2026, 8, 10, 22, 0),
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"][0]["checklist"] == "gym-bag"
    assert _without_kind(view["anchors"]) == document["anchors"]


def test_adding_an_anchor_can_decline_the_name_match_checklist(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)

    view = add_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=90,
        checklist=None,
        now=datetime(2026, 8, 10, 22, 0),
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert document["anchors"][0]["checklist"] is None
    assert _without_kind(view["anchors"]) == document["anchors"]


def test_editing_an_anchor_can_change_or_clear_its_checklist(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=90,
        now=now,
    )
    item_id = added["anchors"][0]["id"]

    changed = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, checklist="sauna-kit", now=now
    )
    cleared = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, checklist=None, now=now)
    flushed = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert changed["anchors"][0]["checklist"] == "sauna-kit"
    assert cleared["anchors"][0]["checklist"] is None
    assert flushed["anchors"][0]["checklist"] is None
    assert flushed["anchors"][0]["id"] == item_id


def test_editing_an_anchor_without_a_checklist_still_suggests_on_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop",
        name="Standup",
        start="09:00",
        duration_minutes=30,
        checklist=None,
        now=now,
    )
    item_id = added["anchors"][0]["id"]

    view = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, name="Gym", now=now)
    flushed = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert view["anchors"][0]["checklist"] == "gym-bag"
    assert flushed["anchors"][0]["checklist"] == "gym-bag"


def test_pre_attached_checklist_stays_without_a_re_prompt(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "accepted",
            "drafts": [],
            "anchors": [
                {
                    "id": "a1",
                    "name": "Gym",
                    "start": "18:00",
                    "duration_minutes": 90,
                    "checklist": "gym-bag",
                }
            ],
            "flexes": [
                {
                    "id": "f1",
                    "name": "Sauna",
                    "duration_minutes": 45,
                    "start": None,
                    "checklist": "sauna-kit",
                }
            ],
            "undo": {"past": [], "future": []},
        },
    )

    renamed = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id="a1", name="Sauna", now=now)
    flushed = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert renamed["anchors"][0]["checklist"] == "gym-bag"
    assert flushed["anchors"][0]["checklist"] == "gym-bag"
    assert flushed["flexes"][0]["checklist"] == "sauna-kit"


def test_typed_rows_on_an_anchor_survive_reload_and_reach_the_plan(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="07:00",
        duration_minutes=15,
        checklist_items=["Passport", "  Charger  ", "", "Boarding pass", "   "],
        now=now,
    )
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert view["anchors"][0]["checklist"] is None
    assert view["anchors"][0]["checklist_items"] == [
        "Passport",
        "Charger",
        "Boarding pass",
    ]
    assert view["anchors"][0]["checklist_kind"] == "literal"
    assert document["anchors"][0]["checklist"] is None
    assert document["anchors"][0]["checklist_items"] == [
        "Passport",
        "Charger",
        "Boarding pass",
    ]

    reloaded = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert reloaded["anchors"][0]["checklist_items"] == [
        "Passport",
        "Charger",
        "Boarding pass",
    ]
    assert not (tmp_path / "data" / "checklists").exists()

    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    plan_html = plan_path.read_text(encoding="utf-8")
    assert '"6am Taxi"' in plan_html
    assert '"Passport"' in plan_html
    assert '"Charger"' in plan_html
    assert '"Boarding pass"' in plan_html


def test_typed_rows_on_a_flex_reach_the_plan_once_placed(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    added = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym",
        duration_minutes=60,
        checklist_items=["Towel", "Water bottle"],
        now=now,
    )
    item_id = added["flexes"][0]["id"]
    assert added["flexes"][0]["checklist_kind"] == "literal"

    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="07:00", now=now)
    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    plan_html = plan_path.read_text(encoding="utf-8")

    assert '"Gym"' in plan_html
    assert '"Towel"' in plan_html
    assert '"Water bottle"' in plan_html


def test_zero_non_blank_rows_leaves_the_item_with_no_checklist_at_all(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Standup",
        start="09:00",
        duration_minutes=30,
        checklist_items=["   ", ""],
        now=now,
    )

    assert view["anchors"][0]["checklist"] is None
    assert view["anchors"][0]["checklist_items"] == []
    assert view["anchors"][0]["checklist_kind"] is None


def test_at_most_one_of_checklist_and_checklist_items_is_set(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    with_rows = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport"],
        now=now,
    )
    anchor = with_rows["anchors"][0]
    assert anchor["checklist"] is None
    assert anchor["checklist_items"] == ["Passport"]

    with_reference = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Sauna trip",
        start="20:00",
        duration_minutes=45,
        checklist="sauna-kit",
        now=now,
    )
    referenced = with_reference["anchors"][1]
    assert referenced["checklist"] == "sauna-kit"
    assert referenced["checklist_items"] == []


def test_typed_rows_survive_renaming_the_item(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport"],
        now=now,
    )
    item_id = added["anchors"][0]["id"]

    # Renaming to "Gym" would ordinarily trigger a name-match checklist
    # suggestion (see _write_checklist_library) but must not clobber rows.
    renamed = edit_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, name="Gym", now=now)

    assert renamed["anchors"][0]["checklist"] is None
    assert renamed["anchors"][0]["checklist_items"] == ["Passport"]


def test_reset_clears_typed_rows_along_with_everything_else(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport"],
        now=now,
    )

    view = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert view["anchors"] == []


def test_undo_restores_typed_rows_after_an_edit(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport"],
        now=now,
    )
    item_id = added["anchors"][0]["id"]

    edited = edit_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        checklist_items=["Passport", "Charger"],
        now=now,
    )
    assert edited["anchors"][0]["checklist_items"] == ["Passport", "Charger"]

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert undone["anchors"][0]["checklist_items"] == ["Passport"]


def test_old_session_file_without_checklist_items_still_loads(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "accepted",
            "drafts": [],
            "anchors": [
                {
                    "id": "a1",
                    "name": "Gym",
                    "start": "18:00",
                    "duration_minutes": 90,
                    "checklist": "gym-bag",
                }
            ],
            "flexes": [],
            "undo": {"past": [], "future": []},
        },
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert view["anchors"][0]["checklist"] == "gym-bag"
    assert view["anchors"][0]["checklist_kind"] == "reference"


def test_editing_the_rows_of_a_referenced_checklist_detaches_it(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist="gym-bag",
        now=now,
    )
    item_id = added["anchors"][0]["id"]
    library_file = tmp_path / "data" / "checklists" / "gym-bag.toml"
    before = library_file.read_bytes()

    edited = edit_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        checklist="gym-bag",
        checklist_items=["Towel", "Lock", "Passport"],
        now=now,
    )
    flushed = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert edited["anchors"][0]["checklist"] is None
    assert edited["anchors"][0]["checklist_items"] == ["Towel", "Lock", "Passport"]
    assert edited["anchors"][0]["checklist_kind"] == "literal"
    assert flushed["anchors"][0]["checklist"] is None
    assert flushed["anchors"][0]["checklist_items"] == ["Towel", "Lock", "Passport"]
    assert library_file.read_bytes() == before


def test_resubmitting_unedited_prefilled_rows_keeps_the_reference(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=90,
        checklist="gym-bag",
        now=now,
    )
    item_id = added["anchors"][0]["id"]

    # Session editor always sends the select's value plus whatever the rows
    # editor holds; a prefilled-but-untouched textarea sends the referenced
    # Checklist's own rows back unchanged, which must not count as an edit.
    resubmitted = edit_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        checklist="gym-bag",
        checklist_items=["Towel", "Lock"],
        now=now,
    )

    assert resubmitted["anchors"][0]["checklist"] == "gym-bag"
    assert resubmitted["anchors"][0]["checklist_items"] == []
    assert resubmitted["anchors"][0]["checklist_kind"] == "reference"


def test_a_detached_item_shows_a_blank_reference_not_the_former_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym",
        duration_minutes=60,
        checklist="gym-bag",
        now=now,
    )
    item_id = added["flexes"][0]["id"]

    detached = edit_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        checklist="gym-bag",
        checklist_items=["Towel"],
        now=now,
    )

    assert detached["flexes"][0]["checklist"] is None
    assert detached["flexes"][0]["checklist_kind"] == "literal"


def test_a_later_library_edit_does_not_reach_a_detached_item(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Gym",
        start="18:00",
        duration_minutes=90,
        checklist="gym-bag",
        now=now,
    )
    item_id = added["anchors"][0]["id"]
    edit_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        checklist="gym-bag",
        checklist_items=["Towel", "Lock", "Sauna cap"],
        now=now,
    )

    # Edit the Library entry directly, as the Library page would.
    (tmp_path / "data" / "checklists" / "gym-bag.toml").write_text(
        'name = "Gym bag"\nitems = ["Towel", "Lock", "New rule"]\n', encoding="utf-8"
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert view["anchors"][0]["checklist"] is None
    assert view["anchors"][0]["checklist_items"] == ["Towel", "Lock", "Sauna cap"]


def test_reattaching_from_the_select_overwrites_typed_rows_and_undo_restores_them(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport", "Charger"],
        now=now,
    )
    item_id = added["anchors"][0]["id"]

    reattached = edit_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        checklist="sauna-kit",
        checklist_items=["Towel"],
        now=now,
    )
    assert reattached["anchors"][0]["checklist"] == "sauna-kit"
    assert reattached["anchors"][0]["checklist_items"] == []
    assert reattached["anchors"][0]["checklist_kind"] == "reference"

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert undone["anchors"][0]["checklist"] is None
    assert undone["anchors"][0]["checklist_items"] == ["Passport", "Charger"]


def test_day_template_seeded_checklist_detaches_the_same_way(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    seeded = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    anchor = next(a for a in seeded["anchors"] if a["name"] == "Standup")
    assert anchor["checklist"] == "morning-out"
    library_file = tmp_path / "data" / "checklists" / "morning-out.toml"
    # apply_template's own fixture (`_write_checklist_library`) doesn't
    # define "morning-out"; give it a real Library entry to detach from.
    library_file.write_text(
        'name = "Morning out"\nitems = ["Keys", "Badge"]\n', encoding="utf-8"
    )
    reseeded = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    anchor = next(a for a in reseeded["anchors"] if a["name"] == "Standup")
    before = library_file.read_bytes()

    detached = edit_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=anchor["id"],
        checklist="morning-out",
        checklist_items=["Keys", "Badge", "Umbrella"],
        now=now,
    )
    view_anchor = next(a for a in detached["anchors"] if a["name"] == "Standup")

    assert view_anchor["checklist"] is None
    assert view_anchor["checklist_items"] == ["Keys", "Badge", "Umbrella"]
    assert view_anchor["checklist_kind"] == "literal"
    assert library_file.read_bytes() == before


def test_daily_activity_checklist_detaches_leaving_its_template_unchanged(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    save_activity_template(
        tmp_path,
        name="Gym routine",
        duration_minutes=60,
        checklist="gym-bag",
        daily=True,
    )
    now = datetime(2026, 8, 10, 22, 0)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    flex = next(f for f in view["flexes"] if f["name"] == "Gym routine")
    assert flex["checklist"] == "gym-bag"
    activity_file = activity_templates_dir(tmp_path / "data") / "gym-routine.toml"
    activity_before = activity_file.read_bytes()
    library_file = tmp_path / "data" / "checklists" / "gym-bag.toml"
    library_before = library_file.read_bytes()

    detached = edit_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=flex["id"],
        checklist="gym-bag",
        checklist_items=["Towel", "Lock", "Extra socks"],
        now=now,
    )

    assert detached["flexes"][0]["checklist"] is None
    assert detached["flexes"][0]["checklist_items"] == ["Towel", "Lock", "Extra socks"]
    assert detached["flexes"][0]["checklist_kind"] == "literal"
    assert library_file.read_bytes() == library_before
    assert activity_file.read_bytes() == activity_before


def test_adding_flex_attaches_a_picked_or_name_match_checklist(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    picked = add_flex(tmp_path, output_dir=tmp_path / "Desktop",
        name="Walk",
        duration_minutes=30,
        checklist="sauna-kit",
        now=now,
    )
    suggested = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", duration_minutes=60, now=now)
    declined = add_flex(tmp_path, output_dir=tmp_path / "Desktop",
        name="Gym",
        duration_minutes=45,
        checklist=None,
        now=now,
    )
    flushed = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert picked["flexes"][0]["checklist"] == "sauna-kit"
    assert suggested["flexes"][1]["checklist"] == "gym-bag"
    assert declined["flexes"][2]["checklist"] is None
    assert [item["checklist"] for item in flushed["flexes"]] == [
        "sauna-kit",
        "gym-bag",
        None,
    ]


def test_editing_flex_can_change_clear_or_suggest_a_checklist(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, checklist=None, now=now
    )
    item_id = added["flexes"][0]["id"]

    changed = edit_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, checklist="sauna-kit", now=now)
    suggested = edit_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, name="Gym", checklist=None, now=now
    )
    named = edit_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, name="Gym", now=now)
    flushed = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert changed["flexes"][0]["checklist"] == "sauna-kit"
    assert suggested["flexes"][0]["checklist"] is None
    assert named["flexes"][0]["checklist"] == "gym-bag"
    assert flushed["flexes"][0]["checklist"] == "gym-bag"
    assert flushed["flexes"][0]["name"] == "Gym"


def test_drafts_cannot_carry_a_checklist(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_session(
        tmp_path,
        {
            "plan_date": "2026-08-11",
            "bounds": {"wake": "06:30", "sleep": "23:00"},
            "template_offer": "pending",
            "drafts": [
                {"id": "d1", "name": "Gym", "checklist": "gym-bag"},
            ],
            "anchors": [],
            "flexes": [],
            "undo": {"past": [], "future": []},
        },
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=datetime(2026, 8, 10, 22, 0))

    assert view["drafts"] == [
        {
            "id": "d1",
            "name": "Gym",
            "stripped_name": "Gym",
            "suggested_start": None,
            "suggested_end": None,
            "suggested_duration_minutes": None,
            "default_kind": "flex",
        }
    ]
    assert "checklist" not in view["drafts"][0]
    assert "checklist" not in document["drafts"][0]


def test_undo_of_add_restores_the_previous_session(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert added["flexes"][0]["name"] == "Walk"
    assert view["flexes"] == []
    assert view["anchors"] == []
    assert view["drafts"] == []
    assert view["template_offer"] == "pending"
    assert view["can_undo"] is False
    assert view["can_redo"] is True
    assert "undo" not in view
    assert document["flexes"] == []
    assert "undo" not in document["undo"]["future"][0]


def test_redo_restores_the_undone_session(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    view = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert view["flexes"] == added["flexes"]
    assert view["flexes"][0]["id"] == added["flexes"][0]["id"]
    assert view["can_undo"] is True
    assert view["can_redo"] is False
    assert "undo" not in view
    assert document["flexes"] == _without_kind(added["flexes"])
    assert document["undo"]["future"] == []


def test_a_new_mutation_after_undo_clears_redo(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)

    view = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert [draft["name"] for draft in view["drafts"]] == ["Call dentist"]
    assert view["flexes"] == []
    assert view["can_redo"] is False
    assert document["undo"]["future"] == []


def test_undo_of_empty_stack_is_a_noop(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert view["can_undo"] is False
    assert view["can_redo"] is False
    assert view["flexes"] == []
    assert not (tmp_path / "data" / "session.json").exists()


def test_reset_is_undoable_and_restores_the_same_ids(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    reset = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert reset["flexes"] == []
    assert reset["can_undo"] is True
    assert reset["template_offer"] == "pending"
    assert view["flexes"] == added["flexes"]
    assert view["flexes"][0]["id"] == added["flexes"][0]["id"]
    assert view["can_undo"] is True
    assert view["can_redo"] is True


def test_oldest_undo_step_ages_off_after_twenty(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    first = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="keep-me", now=now)
    for index in range(20):
        add_draft(tmp_path, output_dir=tmp_path / "Desktop", name=f"later-{index}", now=now)

    for _ in range(20):
        undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    names = [draft["name"] for draft in view["drafts"]]
    assert "keep-me" in names
    assert names[0] == first["drafts"][0]["name"]
    assert view["drafts"][0]["id"] == first["drafts"][0]["id"]
    assert view["can_undo"] is False


def test_submit_is_not_an_undo_step_and_does_not_touch_the_stack(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_anchor(tmp_path, output_dir=tmp_path / "Desktop", name="Gym", start="18:00", duration_minutes=90, now=now
    )
    before = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    after = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert after["undo"] == before["undo"]
    assert after["anchors"] == _without_kind(added["anchors"])
    assert (tmp_path / "Desktop" / PLAN_FILENAME).exists()


def test_undo_after_submit_restores_session_and_leaves_plan_html(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=added["flexes"][0]["id"], now=now)
    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    submitted = plan_path.read_text(encoding="utf-8")

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert view["flexes"] == added["flexes"]
    assert view["flexes"][0]["id"] == added["flexes"][0]["id"]
    assert plan_path.read_text(encoding="utf-8") == submitted
    assert "Walk" not in submitted


def test_undo_of_template_apply_is_one_step(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    applied = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert applied["template_offer"] == "accepted"
    assert len(applied["anchors"]) == 1
    assert len(applied["flexes"]) == 1
    assert view["anchors"] == []
    assert view["flexes"] == []
    assert view["template_offer"] == "pending"
    assert view["can_undo"] is False
    assert view["can_redo"] is True


def test_undo_restores_edits_drop_place_change_duration_and_promote(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    flex = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)
    flex_id = flex["flexes"][0]["id"]
    edit_flex(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=flex_id,
        name="Long walk",
        duration_minutes=45,
        checklist="gym-bag",
        now=now,
    )
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)["flexes"][0]["name"] == "Walk"
    assert session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)["flexes"][0]["checklist"] is None

    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, start="07:00", now=now)
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)["flexes"][0]["start"] is None

    change_flex_duration(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, duration_minutes=10, now=now)
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)["flexes"][0]["duration_minutes"] == 30

    drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, now=now)
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)["flexes"][0]["id"] == flex_id

    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="07:00", now=now)
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)["bounds"]["wake"] == "06:30"

    draft = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=now)
    promote_draft(tmp_path, output_dir=tmp_path / "Desktop",
        item_id=draft["drafts"][0]["id"],
        kind="flex",
        duration_minutes=20,
        now=now,
    )
    undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    restored = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert restored["drafts"][0]["id"] == draft["drafts"][0]["id"]
    assert restored["drafts"][0]["name"] == "Call dentist"


def test_undo_of_template_decline_restores_pending_offer(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    declined = decline_template(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert declined["template_offer"] == "declined"
    assert declined["show_template_offer"] is False
    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is True
    assert view["can_redo"] is True


def test_undo_stack_survives_same_night_resume(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    evening = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=evening)
    drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=added["flexes"][0]["id"], now=evening)

    later = datetime(2026, 8, 10, 23, 30)
    resumed = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=later)
    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=later)

    assert resumed["flexes"] == []
    assert len(resumed["undo"]["past"]) >= 1
    assert view["flexes"][0]["id"] == added["flexes"][0]["id"]
    assert view["plan_date"] == "2026-08-11"


def _write_named_day_template(tmp_path: Path, template_id: str) -> None:
    templates = tmp_path / "data" / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    (templates / f"{template_id}.toml").write_text(
        """
[[anchor]]
name = "Travel prep"
start = "06:00"
duration = 30

[[flex]]
name = "Pack"
duration = 20
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _write_activity_template(
    tmp_path: Path, activity_id: str, *, name: str, duration: int, start: str | None = None
) -> None:
    directory = tmp_path / "data" / "activity-templates"
    directory.mkdir(parents=True, exist_ok=True)
    lines = [f'name = "{name}"', f"duration = {duration}"]
    if start is not None:
        lines.append(f'start = "{start}"')
    (directory / f"{activity_id}.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_apply_named_day_template_seeds_a_blank_session(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_named_day_template(tmp_path, "travel-day")
    now = datetime(2026, 8, 10, 22, 0)

    view = apply_named_day_template(tmp_path, output_dir=tmp_path / "Desktop", template_id="travel-day", now=now)

    assert [anchor["name"] for anchor in view["anchors"]] == ["Travel prep"]
    assert [flex["name"] for flex in view["flexes"]] == ["Pack"]
    assert view["template_offer"] == "accepted"


def test_apply_named_day_template_applies_template_bounds(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    (templates / "monday.toml").write_text(
        'name = "Monday"\nwake = "09:00"\nsleep = "23:30"\n',
        encoding="utf-8",
    )

    view = apply_named_day_template(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        template_id="monday",
        now=datetime(2026, 8, 10, 22, 0),
    )

    assert view["bounds"] == {"wake": "09:00", "sleep": "23:30"}


def test_apply_named_day_template_is_a_no_op_when_session_has_items(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_named_day_template(tmp_path, "travel-day")
    now = datetime(2026, 8, 10, 22, 0)
    added = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)

    view = apply_named_day_template(tmp_path, output_dir=tmp_path / "Desktop", template_id="travel-day", now=now)

    assert [flex["name"] for flex in view["flexes"]] == ["Walk"]
    assert view["flexes"][0]["id"] == added["flexes"][0]["id"]


def test_apply_named_day_template_is_a_no_op_when_template_is_missing(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = apply_named_day_template(tmp_path, output_dir=tmp_path / "Desktop", template_id="does-not-exist", now=now)

    assert view["anchors"] == []


def test_anchor_from_activity_template_keeps_its_activity_template_id_across_reload(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_activity_template(tmp_path, "standup", name="Standup", duration=15, start="07:00")
    templates = tmp_path / "data" / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    (templates / "tuesday.toml").write_text(
        '[[anchor]]\nactivity = "standup"\n', encoding="utf-8"
    )
    now = datetime(2026, 8, 10, 22, 0)

    apply_named_day_template(tmp_path, output_dir=tmp_path / "Desktop", template_id="tuesday", now=now)
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert len(view["anchors"]) == 1
    assert view["anchors"][0]["activity_template_id"] == "standup"
    assert view["flexes"] == []


def test_insert_activity_template_adds_an_anchor_and_flushes(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_activity_template(tmp_path, "therapy", name="Therapy", duration=50, start="16:00")
    now = datetime(2026, 8, 10, 22, 0)

    view = insert_activity_template(tmp_path, output_dir=tmp_path / "Desktop", activity_id="therapy", now=now)
    document = json.loads(
        (tmp_path / "data" / "session.json").read_text(encoding="utf-8")
    )

    assert len(view["anchors"]) == 1
    assert view["anchors"][0]["name"] == "Therapy"
    assert view["anchors"][0]["start"] == "16:00"
    assert view["anchors"][0]["duration_minutes"] == 50
    assert view["anchors"][0]["id"]
    assert document["anchors"] == _without_kind(view["anchors"])


def test_insert_activity_template_adds_a_flex_when_no_start(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_activity_template(tmp_path, "deep-work", name="Deep work", duration=90)
    now = datetime(2026, 8, 10, 22, 0)

    view = insert_activity_template(tmp_path, output_dir=tmp_path / "Desktop", activity_id="deep-work", now=now)

    assert len(view["flexes"]) == 1
    assert view["flexes"][0]["name"] == "Deep work"
    assert view["flexes"][0]["start"] is None
    assert view["flexes"][0]["duration_minutes"] == 90
    assert view["flexes"][0]["id"]


def test_insert_activity_template_works_when_session_already_has_items(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_activity_template(tmp_path, "deep-work", name="Deep work", duration=90)
    now = datetime(2026, 8, 10, 22, 0)
    add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Walk", duration_minutes=30, now=now)

    view = insert_activity_template(tmp_path, output_dir=tmp_path / "Desktop", activity_id="deep-work", now=now)

    assert {flex["name"] for flex in view["flexes"]} == {"Walk", "Deep work"}


def test_insert_activity_template_is_a_no_op_when_missing(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)

    view = insert_activity_template(tmp_path, output_dir=tmp_path / "Desktop", activity_id="does-not-exist", now=now)

    assert view["anchors"] == []
    assert view["flexes"] == []


def test_suggest_activity_takes_precedence_over_bare_checklist_match(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    _write_activity_template(tmp_path, "gym", name="Gym", duration=60, start="18:00")

    suggestion = suggest_activity(tmp_path, "Gym")

    assert suggestion == {
        "kind": "activity",
        "activity_id": "gym",
        "name": "Gym",
        "start": "18:00",
        "duration_minutes": 60,
        "checklist": None,
    }


def test_suggest_activity_falls_back_to_bare_checklist_match(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)

    suggestion = suggest_activity(tmp_path, "Sauna kit")

    assert suggestion == {"kind": "checklist", "checklist_id": "sauna-kit"}


def test_suggest_activity_returns_none_when_nothing_matches(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    assert suggest_activity(tmp_path, "Nothing here") is None


def test_suggest_activity_matches_stripped_name_from_a_timed_draft_name(
    tmp_path: Path,
) -> None:
    """A Draft named 'Tutoring 16:30' ships stripped_name 'Tutoring' (see
    name_times parsing, ticket #78); a real client sends that stripped name
    to /api/suggest-activity, so suggest_activity must match it against an
    Activity Template named 'Tutoring', carrying over that template's own
    start/duration/checklist bundle (the JS precedence fix in sheetPromote
    ensures the parsed 16:30 wins over the template's own start client-side)."""

    _write_defaults(tmp_path)
    _write_checklist_library(tmp_path)
    _write_activity_template(tmp_path, "tutoring", name="Tutoring", duration=90, start="17:00")

    result = parse_name_time("Tutoring 16:30")
    assert result.stripped_name == "Tutoring"
    assert result.start is not None

    suggestion = suggest_activity(tmp_path, result.stripped_name)

    assert suggestion == {
        "kind": "activity",
        "activity_id": "tutoring",
        "name": "Tutoring",
        "start": "17:00",
        "duration_minutes": 90,
        "checklist": None,
    }


def test_refresh_icloud_items_adds_new_items_to_an_existing_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A restart picks up items added to iCloud after the Session was created."""
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import refresh_icloud_items

    _write_defaults(tmp_path)
    batches = [
        ClassifiedIcloudItems(drafts=[ImportedItem(name="Call dentist")]),
        ClassifiedIcloudItems(
            drafts=[ImportedItem(name="Call dentist"), ImportedItem(name="Wash bedsheets")]
        ),
    ]

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return batches[min(len(seen), len(batches) - 1)]

    seen: list[int] = []
    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    seen.append(1)

    document = refresh_icloud_items(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert [draft["name"] for draft in document["drafts"]] == [
        "Call dentist",
        "Wash bedsheets",
    ]


def test_refresh_icloud_items_does_not_resurrect_a_deleted_item(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import refresh_icloud_items, save_session

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(drafts=[ImportedItem(name="Call dentist")])

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    document["drafts"] = []
    save_session(tmp_path, document)

    refreshed = refresh_icloud_items(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert refreshed["drafts"] == []


def test_seed_icloud_items_seeds_overdue_draft_with_overdue_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import add_draft, load_session, session_view

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            drafts=[
                ImportedItem(name="Overdue invoice", overdue=True),
                ImportedItem(name="Today errand", overdue=False),
            ]
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert len(document["drafts"]) == 2
    assert document["drafts"][0]["name"] == "Overdue invoice"
    assert document["drafts"][0]["overdue"] is True
    assert document["drafts"][1]["name"] == "Today errand"
    assert document["drafts"][1].get("overdue", False) is False

    # Also test manual draft added via add_draft has overdue=False
    view = add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Manual draft", now=now)
    assert len(view["drafts"]) == 3
    assert view["drafts"][0]["name"] == "Overdue invoice"
    assert view["drafts"][0]["overdue"] is True
    assert view["drafts"][1]["name"] == "Today errand"
    assert view["drafts"][1].get("overdue", False) is False
    assert view["drafts"][2]["name"] == "Manual draft"
    assert view["drafts"][2].get("overdue", False) is False


def test_dropping_overdue_draft_persists_across_session_reload_and_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import drop_draft, load_session, refresh_icloud_items

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            drafts=[
                ImportedItem(name="Overdue task", overdue=True),
            ]
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert len(document["drafts"]) == 1
    assert document["drafts"][0]["overdue"] is True
    assert "draft|Overdue task|" in document["icloud_seen"]
    draft_id = document["drafts"][0]["id"]

    drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, now=now)

    # Across reload / restart: load_session reads from disk
    reloaded = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert reloaded["drafts"] == []
    assert "draft|Overdue task|" in reloaded["icloud_seen"]

    # Refreshing icloud does not resurrect dropped overdue draft
    refreshed = refresh_icloud_items(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert refreshed["drafts"] == []
    assert "draft|Overdue task|" in refreshed["icloud_seen"]


def test_resetting_session_restores_dropped_overdue_drafts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import time
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import drop_draft, load_session, reset_session

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            anchors=[
                ImportedItem(name="Morning sync", start=time(9, 0), duration_minutes=30),
            ],
            drafts=[
                ImportedItem(name="Overdue invoice", overdue=True, note="Invoice #42"),
                ImportedItem(name="Buy milk", overdue=False),
            ],
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert len(document["drafts"]) == 2
    assert document["drafts"][0]["name"] == "Overdue invoice"
    assert document["drafts"][0]["overdue"] is True
    assert document["drafts"][0]["note"] == "Invoice #42"

    overdue_id = document["drafts"][0]["id"]
    drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=overdue_id, now=now)

    reloaded = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert len(reloaded["drafts"]) == 1
    assert reloaded["drafts"][0]["name"] == "Buy milk"

    reset = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert len(reset["drafts"]) == 2
    assert reset["drafts"][0]["name"] == "Overdue invoice"
    assert reset["drafts"][0]["overdue"] is True
    assert reset["drafts"][0]["note"] == "Invoice #42"
    assert reset["drafts"][1]["name"] == "Buy milk"
    assert reset["drafts"][1].get("overdue", False) is False
    assert len(reset["anchors"]) == 1
    assert reset["anchors"][0]["name"] == "Morning sync"

    persisted = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert "draft|Overdue invoice|" in persisted["icloud_seen"]


def test_overdue_reminders_reappear_on_subsequent_plan_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import drop_draft, load_session

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            drafts=[
                ImportedItem(name="Uncompleted chore", overdue=True, note="Clean garage"),
            ]
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    # Day 1
    now_day1 = datetime(2026, 8, 10, 22, 0)
    doc_day1 = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now_day1)
    assert len(doc_day1["drafts"]) == 1
    assert doc_day1["drafts"][0]["name"] == "Uncompleted chore"
    assert doc_day1["drafts"][0]["overdue"] is True

    # Drop it on Day 1
    chore_id = doc_day1["drafts"][0]["id"]
    drop_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=chore_id, now=now_day1)
    doc_day1_after = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now_day1)
    assert doc_day1_after["drafts"] == []

    # Day 2: New session initialized on a subsequent plan date
    now_day2 = datetime(2026, 8, 11, 22, 0)
    doc_day2 = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now_day2)
    assert doc_day2["plan_date"] == "2026-08-12"
    # Unfinished overdue reminder reappears fresh
    assert len(doc_day2["drafts"]) == 1
    assert doc_day2["drafts"][0]["name"] == "Uncompleted chore"
    assert doc_day2["drafts"][0]["overdue"] is True
    assert doc_day2["drafts"][0]["note"] == "Clean garage"


def test_promoting_overdue_draft_to_anchor_flex_or_todo_produces_clean_items(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import load_session, promote_draft, session_view

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(
            drafts=[
                ImportedItem(name="Dentist", overdue=True),
                ImportedItem(name="Gym workout", overdue=True),
                ImportedItem(name="Review PR", overdue=True, note="Check unit tests"),
            ]
        )

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert len(document["drafts"]) == 3

    id_anchor = document["drafts"][0]["id"]
    id_flex = document["drafts"][1]["id"]
    id_todo = document["drafts"][2]["id"]

    # 1. Promote to Anchor
    promote_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=id_anchor,
        kind="anchor",
        start="10:00",
        duration_minutes=45,
        now=now,
    )

    # 2. Promote to Flex
    promote_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=id_flex,
        kind="flex",
        duration_minutes=60,
        now=now,
    )

    # 3. Promote to To-do
    promote_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=id_todo,
        kind="todo",
        now=now,
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert view["drafts"] == []

    # Anchor checks
    assert len(view["anchors"]) == 1
    anchor = view["anchors"][0]
    assert anchor["name"] == "Dentist"
    assert anchor["start"] == "10:00"
    assert anchor["duration_minutes"] == 45
    assert anchor["source"] == "icloud"
    assert "overdue" not in anchor

    # Flex checks
    assert len(view["flexes"]) == 1
    flex = view["flexes"][0]
    assert flex["name"] == "Gym workout"
    assert flex["duration_minutes"] == 60
    assert flex["source"] == "icloud"
    assert "overdue" not in flex

    # To-do checks
    assert len(view["todos"]) == 1
    todo = view["todos"][0]
    assert todo["name"] == "Review PR"
    assert todo["note"] == "Check unit tests"
    assert "overdue" not in todo

    # Check backend session JSON directly on disk
    persisted = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert "overdue" not in persisted["anchors"][0]
    assert "overdue" not in persisted["flexes"][0]
    assert "overdue" not in persisted["todos"][0]


def test_overdue_draft_note_carries_over_cleanly_when_promoted_to_todo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import load_session, promote_draft

    _write_defaults(tmp_path)

    note_text = "Important details: call 555-1234 before noon\nRef: ABC-99"
    monkeypatch.setattr(
        "tomorrow.session.try_import_icloud_items",
        lambda data_dir, plan_date, *, existing_anchors: ClassifiedIcloudItems(
            drafts=[ImportedItem(name="Overdue billing inquiry", overdue=True, note=note_text)]
        ),
    )

    now = datetime(2026, 8, 10, 22, 0)
    document = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    draft = document["drafts"][0]
    assert draft["name"] == "Overdue billing inquiry"
    assert draft["note"] == note_text
    assert draft["overdue"] is True

    view = promote_draft(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=draft["id"],
        kind="todo",
        now=now,
    )

    assert len(view["todos"]) == 1
    todo = view["todos"][0]
    assert todo["name"] == "Overdue billing inquiry"
    assert todo["note"] == note_text
    assert "overdue" not in todo



def _now() -> datetime:
    return datetime(2026, 8, 10, 22, 0)


def test_add_edit_and_drop_todo_in_insertion_order(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    add_todo(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=_now())
    view = add_todo(tmp_path, output_dir=tmp_path / "Desktop", name="Pay rent", note="Bank transfer", now=_now())

    assert [item["name"] for item in view["todos"]] == ["Call dentist", "Pay rent"]
    assert view["todos"][1]["note"] == "Bank transfer"

    first_id = view["todos"][0]["id"]
    view = edit_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=first_id, name="Call the dentist", note="555-1234", now=_now())
    assert view["todos"][0]["name"] == "Call the dentist"
    assert view["todos"][0]["note"] == "555-1234"

    view = drop_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=first_id, now=_now())
    assert [item["name"] for item in view["todos"]] == ["Pay rent"]


def test_undo_redo_covers_todo_add_edit_drop(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    view = add_todo(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=_now())
    item_id = view["todos"][0]["id"]
    edit_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, name="Call the dentist", now=_now())
    drop_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, now=_now())

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert [item["name"] for item in view["todos"]] == ["Call the dentist"]

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert [item["name"] for item in view["todos"]] == ["Call dentist"]

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert view["todos"] == []

    view = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert [item["name"] for item in view["todos"]] == ["Call dentist"]


def test_promote_draft_to_todo_carries_imported_note(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=_now())
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    draft_id = view["drafts"][0]["id"]

    view = promote_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, kind="todo", now=_now())

    assert view["drafts"] == []
    assert [item["name"] for item in view["todos"]] == ["Call dentist"]
    assert view["todos"][0]["note"] == ""


def test_todo_to_flex_and_todo_to_anchor_discard_note(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_todo(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", note="555-1234", now=_now())
    todo_id = view["todos"][0]["id"]

    view = convert_todo_to_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=todo_id, duration_minutes=30, now=_now())
    assert view["todos"] == []
    assert len(view["flexes"]) == 1
    assert view["flexes"][0]["name"] == "Call dentist"
    assert view["flexes"][0]["start"] is None

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert view["flexes"] == []
    assert view["todos"][0]["note"] == "555-1234"

    todo_id = view["todos"][0]["id"]
    view = convert_todo_to_anchor(tmp_path, output_dir=tmp_path / "Desktop", item_id=todo_id, start="09:00", duration_minutes=30, now=_now()
    )
    assert view["todos"] == []
    assert len(view["anchors"]) == 1
    assert view["anchors"][0]["start"] == "09:00"

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert view["anchors"] == []
    assert view["todos"][0]["note"] == "555-1234"


def test_flex_to_todo_detaches_checklist_and_undo_restores_it(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Sauna", duration_minutes=30, checklist="sauna-kit", now=_now())
    flex_id = view["flexes"][0]["id"]

    view = convert_flex_to_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, now=_now())
    assert view["flexes"] == []
    assert view["todos"][0]["name"] == "Sauna"
    assert view["todos"][0]["note"] == ""

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert view["todos"] == []
    assert view["flexes"][0]["checklist"] == "sauna-kit"


def test_flex_to_todo_discards_literal_rows_and_undo_restores_them(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Pack for trip",
        duration_minutes=30,
        checklist_items=["Passport", "Charger", "Boarding pass"],
        now=_now(),
    )
    flex_id = view["flexes"][0]["id"]
    assert view["flexes"][0]["checklist_kind"] == "literal"

    view = convert_flex_to_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, now=_now())
    assert view["flexes"] == []
    assert view["todos"][0]["name"] == "Pack for trip"
    assert view["todos"][0]["note"] == ""
    assert "Passport" not in view["todos"][0]["note"]

    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert view["todos"] == []
    assert view["flexes"][0]["checklist_items"] == ["Passport", "Charger", "Boarding pass"]
    assert view["flexes"][0]["checklist_kind"] == "literal"


def test_flex_to_todo_with_no_checklist_converts_without_incident(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Errand", duration_minutes=30, now=_now())
    flex_id = view["flexes"][0]["id"]
    assert view["flexes"][0]["checklist_kind"] is None

    view = convert_flex_to_todo(tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, now=_now())
    assert view["flexes"] == []
    assert view["todos"][0]["name"] == "Errand"
    assert view["todos"][0]["note"] == ""


def test_edit_activity_anchor_to_flex_preserves_placement_and_checklist(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Deep Work",
        start="09:00",
        duration_minutes=90,
        checklist_items=["Focus music", "Water"],
        now=_now(),
    )
    anchor_id = view["anchors"][0]["id"]

    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=anchor_id,
        kind="flex",
        now=_now(),
    )
    assert view["anchors"] == []
    assert len(view["flexes"]) == 1
    flex = view["flexes"][0]
    assert flex["id"] == anchor_id
    assert flex["name"] == "Deep Work"
    assert flex["start"] == "09:00"
    assert flex["duration_minutes"] == 90
    assert flex["checklist_items"] == ["Focus music", "Water"]


def test_edit_activity_flex_to_anchor_placed_and_unplaced(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Placed Flex",
        duration_minutes=45,
        now=_now(),
    )
    placed_id = view["flexes"][0]["id"]
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=placed_id, start="13:00", now=_now())

    # Placed flex converts to anchor preserving its placed start time
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=placed_id,
        kind="anchor",
        now=_now(),
    )
    assert view["flexes"] == []
    assert len(view["anchors"]) == 1
    anchor = view["anchors"][0]
    assert anchor["id"] == placed_id
    assert anchor["start"] == "13:00"
    assert anchor["duration_minutes"] == 45

    # Unplaced flex requires a start time
    view = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Unplaced Flex",
        duration_minutes=30,
        now=_now(),
    )
    unplaced_id = next(f["id"] for f in view["flexes"] if f["name"] == "Unplaced Flex")
    with pytest.raises(ValueError, match="Start time"):
        edit_activity(
            tmp_path,
            output_dir=tmp_path / "Desktop",
            item_id=unplaced_id,
            kind="anchor",
            now=_now(),
        )

    # Providing start time succeeds
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=unplaced_id,
        kind="anchor",
        start="15:00",
        now=_now(),
    )
    unplaced_anchor = next(a for a in view["anchors"] if a["id"] == unplaced_id)
    assert unplaced_anchor["start"] == "15:00"
    assert unplaced_anchor["duration_minutes"] == 30


def test_edit_activity_to_todo_drops_timings_and_checklists(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Meeting",
        start="11:00",
        duration_minutes=30,
        checklist_items=["Slides"],
        now=_now(),
    )
    anchor_id = view["anchors"][0]["id"]

    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=anchor_id,
        kind="todo",
        note="Bring presentation",
        now=_now(),
    )
    assert view["anchors"] == []
    assert len(view["todos"]) == 1
    todo = view["todos"][0]
    assert todo["id"] == anchor_id
    assert todo["name"] == "Meeting"
    assert todo["note"] == "Bring presentation"
    assert "start" not in todo
    assert "duration_minutes" not in todo
    assert "checklist" not in todo


def test_edit_activity_todo_conversions(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_todo(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Tidy desk",
        note="Clean screen and wipe desk",
        now=_now(),
    )
    todo_id = view["todos"][0]["id"]

    # Convert to Flex -> start is None, duration defaults to 30, note dropped
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=todo_id,
        kind="flex",
        now=_now(),
    )
    assert view["todos"] == []
    assert len(view["flexes"]) == 1
    flex = view["flexes"][0]
    assert flex["id"] == todo_id
    assert flex["start"] is None
    assert flex["duration_minutes"] == 30
    assert "note" not in flex

    # Convert another Todo to Anchor -> start defaults to 09:00, duration defaults to 30
    view = add_todo(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Call plumber",
        note="Leaking faucet",
        now=_now(),
    )
    todo2_id = view["todos"][0]["id"]
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=todo2_id,
        kind="anchor",
        now=_now(),
    )
    assert view["todos"] == []
    anchor = next(a for a in view["anchors"] if a["id"] == todo2_id)
    assert anchor["name"] == "Call plumber"
    assert anchor["start"] == "09:00"
    assert anchor["duration_minutes"] == 30
    assert "note" not in anchor


def test_edit_activity_daily_conversion_clears_daily_source(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    save_activity_template(
        tmp_path, name="Yoga", duration_minutes=30, daily=True
    )
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    daily_flex = next(f for f in view["flexes"] if f["name"] == "Yoga")
    assert daily_flex["source"] == "daily"
    item_id = daily_flex["id"]

    # Convert Daily Flex to Anchor -> daily source cleared
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        kind="anchor",
        start="08:00",
        now=_now(),
    )
    anchor = next(a for a in view["anchors"] if a["id"] == item_id)
    assert anchor.get("source") != "daily"

    # Convert Anchor to To-do -> daily source cleared
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        kind="todo",
        now=_now(),
    )
    todo = next(t for t in view["todos"] if t["id"] == item_id)
    assert todo.get("source") != "daily"


def test_edit_activity_undo_redo_round_trip(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    view = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Sprint Review",
        start="14:00",
        duration_minutes=45,
        now=_now(),
    )
    item_id = view["anchors"][0]["id"]

    # Anchor -> Flex
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        kind="flex",
        now=_now(),
    )
    assert len(view["flexes"]) == 1
    assert len(view["anchors"]) == 0

    # Flex -> To-do
    view = edit_activity(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=item_id,
        kind="todo",
        now=_now(),
    )
    assert len(view["todos"]) == 1
    assert len(view["flexes"]) == 0

    # Undo -> back to Flex
    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert len(view["flexes"]) == 1
    assert len(view["todos"]) == 0
    assert view["flexes"][0]["start"] == "14:00"

    # Undo -> back to Anchor
    view = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert len(view["anchors"]) == 1
    assert len(view["flexes"]) == 0
    assert view["anchors"][0]["start"] == "14:00"

    # Redo -> back to Flex
    view = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert len(view["flexes"]) == 1
    assert len(view["anchors"]) == 0

    # Redo -> back to To-do
    view = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert len(view["todos"]) == 1
    assert len(view["flexes"]) == 0


def test_reset_clears_todos_and_todos_only_session_is_not_blank(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    add_todo(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", now=_now())

    view = apply_named_day_template(tmp_path, output_dir=tmp_path / "Desktop", template_id="tuesday", now=_now())
    assert view["anchors"] == []
    assert view["flexes"] == []
    assert [item["name"] for item in view["todos"]] == ["Call dentist"]

    view = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert view["todos"] == []


def test_submit_succeeds_with_todos_and_still_refuses_with_a_draft(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    add_todo(tmp_path, output_dir=tmp_path / "Desktop", name="Call dentist", note="Ask about Friday\nBring insurance card", now=_now())

    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    content = plan_path.read_text(encoding="utf-8")

    assert '<div class="prep-heading">To-dos</div>' in content
    assert "Call dentist" in content
    assert "Ask about Friday" in content
    assert "Bring insurance card" in content

    add_draft(tmp_path, output_dir=tmp_path / "Desktop", name="Undecided", now=_now())
    with pytest.raises(PlanBlockedError):
        submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())


def test_submit_omits_todos_section_when_there_are_none(tmp_path: Path) -> None:
    _write_defaults(tmp_path)

    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    content = plan_path.read_text(encoding="utf-8")

    assert "To-dos" not in content


def test_renamed_imported_draft_keeps_its_new_name_across_a_reimport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tomorrow.icloud import ClassifiedIcloudItems, ImportedItem
    from tomorrow.session import refresh_icloud_items

    _write_defaults(tmp_path)

    def fake_import(data_dir, plan_date, *, existing_anchors):
        return ClassifiedIcloudItems(drafts=[ImportedItem(name="Call dentist")])

    monkeypatch.setattr("tomorrow.session.try_import_icloud_items", fake_import)

    now = datetime(2026, 8, 10, 22, 0)
    seeded = load_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    draft_id = seeded["drafts"][0]["id"]
    edit_draft(tmp_path, output_dir=tmp_path / "Desktop", item_id=draft_id, name="Dentist re: crown", now=now)

    refreshed = refresh_icloud_items(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    assert len(refreshed["drafts"]) == 1
    assert refreshed["drafts"][0]["name"] == "Dentist re: crown"


def _write_daily_activities(tmp_path: Path) -> None:
    save_activity_template(
        tmp_path, name="Deep Work", duration_minutes=90, daily=True
    )
    save_activity_template(
        tmp_path, name="Yoga Nidra", duration_minutes=20, daily=True
    )


def test_new_session_holds_one_unplaced_daily_flex_per_daily_activity(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    save_activity_template(
        tmp_path, name="Therapy", duration_minutes=50, start="16:00"
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    daily_flexes = {flex["name"]: flex for flex in view["flexes"]}
    assert set(daily_flexes) == {"Deep Work", "Yoga Nidra"}
    assert daily_flexes["Deep Work"]["source"] == "daily"
    assert daily_flexes["Deep Work"]["start"] is None
    assert daily_flexes["Deep Work"]["duration_minutes"] == 90
    assert daily_flexes["Deep Work"]["activity_template_id"] == "deep-work"
    assert view["anchors"] == []


def test_reset_re_adds_daily_activities_and_undo_restores_prior_session(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    dropped_id = next(f["id"] for f in view["flexes"] if f["name"] == "Deep Work")
    view = drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=dropped_id, now=_now())
    assert "Deep Work" not in [f["name"] for f in view["flexes"]]

    reset = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert sorted(f["name"] for f in reset["flexes"]) == ["Deep Work", "Yoga Nidra"]

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert "Deep Work" not in [f["name"] for f in undone["flexes"]]


def test_dropping_a_daily_flex_then_undo_restores_it(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    item_id = next(f["id"] for f in view["flexes"] if f["name"] == "Deep Work")

    dropped = drop_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, now=_now())
    assert "Deep Work" not in [f["name"] for f in dropped["flexes"]]

    restored = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert item_id in [f["id"] for f in restored["flexes"]]


def test_editing_activity_template_after_session_exists_does_not_change_session(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    save_activity_template(
        tmp_path, id="deep-work", name="Deep Work", duration_minutes=120, daily=True
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    deep_work = next(f for f in view["flexes"] if f["name"] == "Deep Work")
    assert deep_work["duration_minutes"] == 90

    reset = reset_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    deep_work = next(f for f in reset["flexes"] if f["name"] == "Deep Work")
    assert deep_work["duration_minutes"] == 120


def test_non_daily_activity_templates_are_not_added_to_new_session(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    save_activity_template(
        tmp_path, name="Deep Work", duration_minutes=90
    )

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    assert view["flexes"] == []


def test_inserting_a_daily_activity_by_hand_adds_a_second_copy_without_source(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert len([f for f in view["flexes"] if f["name"] == "Deep Work"]) == 1

    view = insert_activity_template(tmp_path, output_dir=tmp_path / "Desktop", activity_id="deep-work", now=_now())

    deep_work_copies = [f for f in view["flexes"] if f["name"] == "Deep Work"]
    assert len(deep_work_copies) == 2
    assert any(f.get("source") is None for f in deep_work_copies)


def test_weekday_offer_shows_when_session_holds_only_daily_and_icloud_items(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_tuesday_template(tmp_path)
    _write_daily_activities(tmp_path)

    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    assert view["flexes"]
    assert view["show_template_offer"] is True


def test_plan_html_does_not_include_daily_source_marker(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    item_id = next(f["id"] for f in view["flexes"] if f["name"] == "Deep Work")
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="07:00", now=_now())
    other_id = next(f["id"] for f in view["flexes"] if f["name"] == "Yoga Nidra")
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=other_id, start="09:00", now=_now())

    plan_path = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    content = plan_path.read_text(encoding="utf-8")

    assert "daily" not in content.lower()


def test_apply_removes_daily_flex_duplicated_by_activity_reference(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "tuesday.toml").write_text(
        '[[flex]]\nactivity = "deep-work"\n', encoding="utf-8"
    )

    view = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    deep_work_flexes = [f for f in view["flexes"] if f["name"] == "Deep Work"]
    assert len(deep_work_flexes) == 1
    assert deep_work_flexes[0].get("source") is None
    assert any(f["name"] == "Yoga Nidra" for f in view["flexes"])


def test_apply_removes_daily_flex_duplicated_by_case_insensitive_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "tuesday.toml").write_text(
        '[[anchor]]\nname = "deep work"\nstart = "09:00"\nduration = 90\n',
        encoding="utf-8",
    )

    view = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    assert [f["name"] for f in view["flexes"]] == ["Yoga Nidra"]
    assert view["anchors"][0]["name"] == "deep work"


def test_apply_removes_a_placed_or_resized_daily_flex_when_duplicated(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "tuesday.toml").write_text(
        '[[flex]]\nactivity = "deep-work"\n', encoding="utf-8"
    )
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    item_id = next(f["id"] for f in view["flexes"] if f["name"] == "Deep Work")
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="07:00", now=_now())
    change_flex_duration(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, duration_minutes=45, now=_now())

    view = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    assert item_id not in [f["id"] for f in view["flexes"]]


def test_undo_after_apply_restores_removed_daily_flex_with_same_id_and_placement(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "tuesday.toml").write_text(
        '[[flex]]\nactivity = "deep-work"\n', encoding="utf-8"
    )
    view = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    item_id = next(f["id"] for f in view["flexes"] if f["name"] == "Deep Work")
    place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=item_id, start="07:00", now=_now())

    apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    restored = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())

    restored_flex = next(f for f in restored["flexes"] if f["id"] == item_id)
    assert restored_flex["start"] == "07:00"
    assert restored_flex["name"] == "Deep Work"


def test_apply_does_not_remove_a_hand_added_flex_with_matching_name(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_daily_activities(tmp_path)
    templates = tmp_path / "data" / "templates"
    templates.mkdir()
    (templates / "tuesday.toml").write_text(
        '[[flex]]\nname = "Deep Work"\nduration = 90\n', encoding="utf-8"
    )

    view = add_flex(tmp_path, output_dir=tmp_path / "Desktop", name="Deep Work", duration_minutes=90, now=_now())
    assert view["template_offer"] == "pending"
    assert view["show_template_offer"] is False

    applied = apply_template(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    assert applied["template_offer"] == "pending"
    assert [f["name"] for f in applied["flexes"]].count("Deep Work") == 2


def test_promote_checklist_writes_a_new_library_checklist_from_an_anchor(
    tmp_path: Path,
) -> None:
    from tomorrow.library import load_checklist_library

    _write_defaults(tmp_path)
    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport", "Charger", "Boarding pass"],
        now=_now(),
    )
    item_id = added["anchors"][0]["id"]

    view = promote_checklist(
        tmp_path,
        output_dir=tmp_path / "Desktop", item_id=item_id, item_kind="anchor", name="Travel Kit", now=_now()
    )

    library = load_checklist_library(tmp_path / "data")
    assert library["travel-kit"].name == "Travel Kit"
    assert library["travel-kit"].items == ("Passport", "Charger", "Boarding pass")

    # The Session item stays literal: no Library reference was adopted.
    promoted_anchor = view["anchors"][0]
    assert promoted_anchor["checklist"] is None
    assert promoted_anchor["checklist_items"] == ["Passport", "Charger", "Boarding pass"]
    assert promoted_anchor["checklist_kind"] == "literal"

    # And the promoted Checklist is immediately offered by the select.
    assert {
        "id": "travel-kit",
        "name": "Travel Kit",
        "items": ["Passport", "Charger", "Boarding pass"],
    } in view["checklists"]


def test_promote_checklist_from_a_flex_leaves_the_flex_literal(tmp_path: Path) -> None:
    from tomorrow.library import load_checklist_library

    _write_defaults(tmp_path)
    added = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Sauna tonight",
        duration_minutes=30,
        checklist_items=["Towel"],
        now=_now(),
    )
    item_id = added["flexes"][0]["id"]

    view = promote_checklist(
        tmp_path,
        output_dir=tmp_path / "Desktop", item_id=item_id, item_kind="flex", name="Sauna Kit v2", now=_now()
    )

    library = load_checklist_library(tmp_path / "data")
    assert library["sauna-kit-v2"].items == ("Towel",)
    assert view["flexes"][0]["checklist_items"] == ["Towel"]
    assert view["flexes"][0]["checklist"] is None


def test_promote_checklist_leaves_the_finished_plan_identical(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="07:00",
        duration_minutes=15,
        checklist_items=["Passport", "Charger"],
        now=_now(),
    )

    plan_before = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    bytes_before = plan_before.read_bytes()
    plan_before.unlink()

    # Start a fresh Session with the same item so submit can run again after
    # promotion (submit shuts down nothing here; it just writes a file).
    (tmp_path / "data" / "session.json").unlink()
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="07:00",
        duration_minutes=15,
        checklist_items=["Passport", "Charger"],
        now=_now(),
    )
    item_id = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=_now())["anchors"][0]["id"]
    promote_checklist(
        tmp_path,
        output_dir=tmp_path / "Desktop", item_id=item_id, item_kind="anchor", name="Travel Kit", now=_now()
    )

    plan_after = submit_session(tmp_path, output_dir=tmp_path / "Desktop", now=_now())
    bytes_after = plan_after.read_bytes()

    assert bytes_before == bytes_after


def test_promote_checklist_rejects_a_colliding_slug_and_leaves_the_file_untouched(
    tmp_path: Path,
) -> None:
    from tomorrow.library import save_checklist

    _write_defaults(tmp_path)
    save_checklist(tmp_path, name="Travel Kit", items=["Old row"])
    checklist_path = tmp_path / "data" / "checklists" / "travel-kit.toml"
    bytes_before = checklist_path.read_bytes()

    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport"],
        now=_now(),
    )
    item_id = added["anchors"][0]["id"]

    with pytest.raises(ValueError):
        promote_checklist(
            tmp_path,
            output_dir=tmp_path / "Desktop",
            item_id=item_id,
            item_kind="anchor",
            name="Travel Kit",
            now=_now(),
        )

    bytes_after = checklist_path.read_bytes()
    assert bytes_before == bytes_after


def test_promote_checklist_does_not_touch_undo_history(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    added = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="6am Taxi",
        start="06:00",
        duration_minutes=15,
        checklist_items=["Passport"],
        now=_now(),
    )
    item_id = added["anchors"][0]["id"]
    before_undo = added["can_undo"]

    view = promote_checklist(
        tmp_path,
        output_dir=tmp_path / "Desktop", item_id=item_id, item_kind="anchor", name="Travel Kit", now=_now()
    )

    assert view["can_undo"] == before_undo
def test_wake_shift_collision_demotes_shifted_anchor_to_flex(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:10", duration_minutes=30, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    assert [a["name"] for a in view["anchors"]] == ["Meeting"]
    meeting = next(a for a in view["anchors"] if a["name"] == "Meeting")
    assert meeting["start"] == "09:10"
    stretch = next(f for f in view["flexes"] if f["name"] == "Stretch")
    assert stretch["start"] is None
    assert stretch["duration_minutes"] == 15


def test_demoted_flex_preserves_checklist_source_and_activity_template_id(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    _write_activity_template(tmp_path, "standup", name="Standup", duration=15, start="06:00")
    templates = tmp_path / "data" / "templates"
    templates.mkdir(parents=True, exist_ok=True)
    (templates / "tuesday.toml").write_text('[[anchor]]\nactivity = "standup"\n', encoding="utf-8")
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    apply_named_day_template(tmp_path, output_dir=tmp_path / "Desktop", template_id="tuesday", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:10", duration_minutes=30, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    assert [a["name"] for a in view["anchors"]] == ["Meeting"]
    standup = next(f for f in view["flexes"] if f["name"] == "Standup")
    assert standup["start"] is None
    assert standup["duration_minutes"] == 15
    assert standup["activity_template_id"] == "standup"


def test_sleep_shift_collision_demotes_shifted_anchor_to_flex(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Call", start="21:00", duration_minutes=20, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="21:15", now=now)

    assert [a["name"] for a in view["anchors"]] == ["Call"]
    call = next(a for a in view["anchors"] if a["name"] == "Call")
    assert call["start"] == "21:00"
    wind_down = next(f for f in view["flexes"] if f["name"] == "Wind-down")
    assert wind_down["start"] is None
    assert wind_down["duration_minutes"] == 15


def test_wake_and_sleep_anchors_each_independently_demote_on_collision(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:10", duration_minutes=30, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Call", start="21:00", duration_minutes=20, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", sleep="21:15", now=now)

    anchor_names = {a["name"] for a in view["anchors"]}
    flex_names = {f["name"] for f in view["flexes"]}
    assert anchor_names == {"Meeting", "Call"}
    assert flex_names == {"Stretch", "Wind-down"}


def test_wake_and_sleep_both_demote_on_collision_in_same_edit_bounds_call(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:10", duration_minutes=30, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Wind-down", start="21:45", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Call", start="21:00", duration_minutes=20, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", sleep="21:15", now=now)

    anchor_names = {a["name"] for a in view["anchors"]}
    assert anchor_names == {"Meeting", "Call"}

    flex_names = {f["name"] for f in view["flexes"]}
    assert flex_names == {"Stretch", "Wind-down"}
    stretch = next(f for f in view["flexes"] if f["name"] == "Stretch")
    wind_down = next(f for f in view["flexes"] if f["name"] == "Wind-down")
    assert stretch["start"] is None
    assert wind_down["start"] is None
    assert stretch["id"] != wind_down["id"]

    meeting = next(a for a in view["anchors"] if a["name"] == "Meeting")
    call = next(a for a in view["anchors"] if a["name"] == "Call")
    assert meeting["start"] == "09:10"
    assert call["start"] == "21:00"


def test_wake_shift_landing_exactly_adjacent_is_not_a_collision(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:15", duration_minutes=30, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    stretch = next(a for a in view["anchors"] if a["name"] == "Stretch")
    assert stretch["start"] == "09:00"
    assert view["flexes"] == []


def test_demoted_flex_is_persisted_on_fresh_read(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:10", duration_minutes=30, now=now
    )
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    document = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))

    assert [a["name"] for a in document["anchors"]] == ["Meeting"]
    stretch = next(f for f in document["flexes"] if f["name"] == "Stretch")
    assert stretch["start"] is None


def test_demoted_flex_surfaces_as_unplaced_blocker_when_it_has_nowhere_to_go(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:00", duration_minutes=780, now=now
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    assert [a["name"] for a in view["anchors"]] == ["Meeting"]
    stretch = next(f for f in view["flexes"] if f["name"] == "Stretch")
    assert stretch["start"] is None
    assert any("Stretch" in blocker for blocker in view["blockers"])


def test_demoted_flex_can_be_placed_into_the_remaining_gap(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Stretch", start="06:00", duration_minutes=15, now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop", name="Meeting", start="09:10", duration_minutes=30, now=now
    )
    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)
    stretch_id = next(f["id"] for f in view["flexes"] if f["name"] == "Stretch")

    placed = place_flex(tmp_path, output_dir=tmp_path / "Desktop", item_id=stretch_id, start="09:40", now=now)

    stretch = next(f for f in placed["flexes"] if f["id"] == stretch_id)
    assert stretch["start"] == "09:40"
    assert not any("Stretch" in blocker for blocker in placed["blockers"])


def test_wake_repair_shifts_anchor_but_leaves_clashing_flex_in_place(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    early = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Early",
        start="06:00",
        duration_minutes=30,
        checklist_items=["Keys"],
        now=now,
    )
    later = add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Later",
        start="15:00",
        duration_minutes=30,
        now=now,
    )
    flex = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Prep",
        duration_minutes=20,
        checklist_items=["Bag"],
        now=now,
    )
    prep_id = next(item for item in flex["flexes"] if item["name"] == "Prep")["id"]
    place_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=prep_id,
        start="09:20",
        now=now,
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="09:00", now=now)

    repaired_early = next(item for item in view["anchors"] if item["name"] == "Early")
    repaired_prep = next(item for item in view["flexes"] if item["name"] == "Prep")
    assert repaired_early["start"] == "09:00"
    # Issue #179, Fit rule: a placed Flex never moves just because an Anchor
    # or day bounds changed, even when the shifted Anchor now clashes with it.
    assert repaired_prep["start"] == "09:20"
    assert repaired_early["checklist_items"] == ["Keys"]
    assert repaired_prep["checklist_items"] == ["Bag"]
    assert next(item for item in view["anchors"] if item["name"] == "Later")["start"] == "15:00"
    assert view["blockers"]

    fresh = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert next(item for item in fresh["flexes"] if item["name"] == "Prep")["start"] == "09:20"


def test_sleep_repair_shifts_anchor_but_leaves_clashing_flex_in_place(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", wake="06:00", sleep="22:00", now=now)
    add_anchor(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Wind-down",
        start="21:45",
        duration_minutes=15,
        now=now,
    )
    connected = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Close-up",
        duration_minutes=20,
        now=now,
    )
    isolated = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Reading",
        duration_minutes=20,
        now=now,
    )
    place_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=next(item for item in connected["flexes"] if item["name"] == "Close-up")["id"],
        start="20:50",
        now=now,
    )
    place_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        item_id=next(item for item in isolated["flexes"] if item["name"] == "Reading")["id"],
        start="18:00",
        now=now,
    )

    view = edit_bounds(tmp_path, output_dir=tmp_path / "Desktop", sleep="21:00", now=now)

    assert next(item for item in view["anchors"] if item["name"] == "Wind-down")["start"] == "20:45"
    # Issue #179, Fit rule: a placed Flex never moves just because an Anchor
    # or day bounds changed, even when it now clashes with the shifted
    # Anchor or runs past the new sleep.
    assert next(item for item in view["flexes"] if item["name"] == "Close-up")["start"] == "20:50"
    assert next(item for item in view["flexes"] if item["name"] == "Reading")["start"] == "18:00"
    assert view["blockers"]


def test_overnight_bounds_repair_orders_after_midnight_and_is_one_undo_step(
    tmp_path: Path,
) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    edit_bounds(
        tmp_path, output_dir=tmp_path / "Desktop", wake="22:00", sleep="06:00", now=now
    )
    add_anchor(
        tmp_path, output_dir=tmp_path / "Desktop",
        name="After midnight", start="01:00", duration_minutes=30, now=now,
    )
    before = session_view(tmp_path, output_dir=tmp_path / "Desktop", now=now)

    changed = edit_bounds(
        tmp_path, output_dir=tmp_path / "Desktop", wake="23:00", sleep="05:00", now=now
    )
    assert changed["bounds"] == {"wake": "23:00", "sleep": "05:00", "sleep_is_next_day": True}
    assert changed["anchors"][0]["start"] == "01:00"
    assert changed["can_undo"] is True

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert undone["bounds"]["wake"] == before["bounds"]["wake"]
    assert undone["bounds"]["sleep"] == before["bounds"]["sleep"]
    assert undone["anchors"][0]["start"] == "01:00"
    persisted = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))
    assert persisted["bounds"] == {
        "wake": before["bounds"]["wake"],
        "sleep": before["bounds"]["sleep"],
    }

    redone = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert redone["bounds"]["wake"] == "23:00"
    assert redone["bounds"]["sleep"] == "05:00"


def test_unplace_flex_clears_start_and_preserves_attributes(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    flex_view = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Reading",
        duration_minutes=45,
        checklist_items=["chapter 1", "chapter 2"],
        now=now,
    )
    flex_id = flex_view["flexes"][0]["id"]
    placed = place_flex(
        tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, start="10:00", now=now
    )
    assert placed["flexes"][0]["start"] == "10:00"

    unplaced = unplace_flex(
        tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, now=now
    )
    item = next(f for f in unplaced["flexes"] if f["id"] == flex_id)
    assert item["start"] is None
    assert item["name"] == "Reading"
    assert item["duration_minutes"] == 45
    assert item["checklist_items"] == ["chapter 1", "chapter 2"]

    persisted = json.loads((tmp_path / "data" / "session.json").read_text(encoding="utf-8"))
    persisted_item = next(f for f in persisted["flexes"] if f["id"] == flex_id)
    assert persisted_item["start"] is None
    assert persisted_item["name"] == "Reading"
    assert persisted_item["duration_minutes"] == 45


def test_unplace_flex_unknown_id_raises_key_error(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    with pytest.raises(KeyError):
        unplace_flex(
            tmp_path, output_dir=tmp_path / "Desktop", item_id="nonexistent-id", now=now
        )


def test_unplace_flex_undo_and_redo_roundtrip(tmp_path: Path) -> None:
    _write_defaults(tmp_path)
    now = datetime(2026, 8, 10, 22, 0)
    flex_view = add_flex(
        tmp_path,
        output_dir=tmp_path / "Desktop",
        name="Study",
        duration_minutes=30,
        now=now,
    )
    flex_id = flex_view["flexes"][0]["id"]
    place_flex(
        tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, start="14:00", now=now
    )

    unplaced = unplace_flex(
        tmp_path, output_dir=tmp_path / "Desktop", item_id=flex_id, now=now
    )
    assert unplaced["flexes"][0]["start"] is None

    undone = undo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert undone["flexes"][0]["start"] == "14:00"

    redone = redo_session(tmp_path, output_dir=tmp_path / "Desktop", now=now)
    assert redone["flexes"][0]["start"] is None

