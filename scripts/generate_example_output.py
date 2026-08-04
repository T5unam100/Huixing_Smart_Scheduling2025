#!/usr/bin/env python3
"""Generate a deterministic timetable JSON directly from the example MySQL dump.

This runner is intentionally dependency-free.  The supplied example dump contains
academic master data and scheduling tasks, but not the session/configuration tables
required by the Flask/SQLAlchemy scheduling path.  It therefore adapts the task-level
settings embedded in schedule_task (week pattern, consecutive periods, campus,
capacity, assigned room/building, and room type) into an offline reproducible run.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


TASK_COLUMNS = [
    "task_id", "academic_year_term", "course_code", "course_name", "teacher_id",
    "teacher_name", "class_composition", "class_id", "course_belonging",
    "course_credit", "class_name", "hour_type", "open_hours", "schedule_hours",
    "total_hours", "priority", "class_size", "course_nature", "campus",
    "is_external", "teaching_department", "week_hours", "consecutive_periods",
    "assigned_room_type", "assigned_room", "assigned_building", "assigned_time",
]
ROOM_COLUMNS = [
    "classroom_id", "classroom_code", "classroom_name", "campus",
    "teaching_building", "floor", "classroom_tag", "classroom_type",
    "exam_capacity", "max_class_capacity", "has_air_conditioning", "is_enabled",
    "classroom_description", "management_department", "weekly_schedule_hours",
    "classroom_area", "desk_chair_type",
]


def split_sql_values(raw: str) -> list[object]:
    values: list[object] = []
    token: list[str] = []
    quoted = False
    index = 0
    while index < len(raw):
        char = raw[index]
        if quoted:
            if char == "\\" and index + 1 < len(raw):
                token.append(raw[index + 1])
                index += 2
                continue
            if char == "'":
                if index + 1 < len(raw) and raw[index + 1] == "'":
                    token.append("'")
                    index += 2
                    continue
                quoted = False
            else:
                token.append(char)
        elif char == "'":
            quoted = True
        elif char == ",":
            values.append(convert_sql_value("".join(token).strip()))
            token = []
        else:
            token.append(char)
        index += 1
    values.append(convert_sql_value("".join(token).strip()))
    return values


def convert_sql_value(value: str) -> object:
    if value.upper() == "NULL":
        return None
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if re.fullmatch(r"-?(?:\d+\.\d*|\d*\.\d+)", value):
        return float(value)
    return value


def load_table(sql: str, table: str, columns: list[str]) -> list[dict[str, object]]:
    prefix = f"INSERT INTO `{table}` VALUES ("
    records = []
    for line in sql.splitlines():
        if not line.startswith(prefix):
            continue
        raw = line[len(prefix):]
        if raw.endswith(");"):
            raw = raw[:-2]
        values = split_sql_values(raw)
        if len(values) != len(columns):
            raise ValueError(
                f"{table} row has {len(values)} values; expected {len(columns)}"
            )
        records.append(dict(zip(columns, values)))
    return records


def parse_week_pattern(value: object) -> tuple[list[int], int]:
    if not value:
        return [], 0
    text = str(value).strip()
    weeks: set[int] = set()
    weekly_hours: int | None = None
    for segment in text.split(","):
        match = re.fullmatch(r"(\d+)(?:-(\d+))?:(\d+)", segment.strip())
        if not match:
            return [], 0
        start = int(match.group(1))
        end = int(match.group(2) or start)
        segment_hours = int(match.group(3))
        if weekly_hours is not None and weekly_hours != segment_hours:
            return [], 0
        weekly_hours = segment_hours
        weeks.update(range(start, end + 1))
    return sorted(weeks), int(weekly_hours or 0)


def normalize_classes(value: object) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def room_candidates(task: dict[str, object], rooms: list[dict[str, object]]) -> list[dict[str, object]]:
    enabled = [room for room in rooms if room["is_enabled"] != 0]
    campus = [room for room in enabled if room["campus"] == task["campus"]]
    capacity = int(task["class_size"] or 0)
    suitable = [room for room in campus if int(room["max_class_capacity"] or 0) >= capacity]
    assigned = str(task["assigned_room"] or "").strip()
    room_type = str(task["assigned_room_type"] or "").strip()
    building = str(task["assigned_building"] or "").strip()

    if assigned:
        exact = [room for room in suitable if room["classroom_name"] == assigned]
        if exact:
            return exact
    if building:
        in_building = [room for room in suitable if room["teaching_building"] == building]
        if in_building:
            suitable = in_building
    if room_type:
        typed = [room for room in suitable if room["classroom_type"] == room_type]
        if typed:
            suitable = typed

    return sorted(
        suitable,
        key=lambda room: (
            int(room["max_class_capacity"] or 100000) - capacity,
            int(room["classroom_id"]),
        ),
    )


def generate(tasks: list[dict[str, object]], rooms: list[dict[str, object]]) -> dict[str, object]:
    teacher_busy: set[tuple[object, int, int, int]] = set()
    class_busy: set[tuple[str, int, int, int]] = set()
    room_busy: set[tuple[object, int, int, int]] = set()
    schedule: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    assigned_room_hits = 0
    room_type_hits = 0
    assigned_room_checks = 0
    room_type_checks = 0
    capacity_ratios: list[float] = []

    def constrainedness(task: dict[str, object]) -> tuple[int, int, int, int]:
        weeks, weekly_hours = parse_week_pattern(task["week_hours"])
        return (
            1 if task["assigned_room"] else 0,
            1 if task["assigned_building"] else 0,
            int(task["priority"] or 0),
            len(weeks) * weekly_hours,
        )

    for task in sorted(tasks, key=constrainedness, reverse=True):
        weeks, weekly_hours = parse_week_pattern(task["week_hours"])
        classes = normalize_classes(task["class_composition"])
        consecutive = max(1, int(task["consecutive_periods"] or 1))
        if not weeks or weekly_hours <= 0:
            failures.append({
                "task_id": task["task_id"], "course_name": task["course_name"],
                "reason": f"invalid week_hours: {task['week_hours']!r}",
            })
            continue
        if weekly_hours % consecutive:
            failures.append({
                "task_id": task["task_id"], "course_name": task["course_name"],
                "reason": "weekly hours are not divisible by consecutive periods",
            })
            continue
        meetings = weekly_hours // consecutive
        candidates = room_candidates(task, rooms)
        if not candidates:
            failures.append({
                "task_id": task["task_id"], "course_name": task["course_name"],
                "reason": "no enabled classroom satisfies campus and capacity",
            })
            continue

        chosen: list[tuple[int, int, dict[str, object]]] = []
        used_days: set[int] = set()
        tentative_teacher: list[tuple[object, int, int, int]] = []
        tentative_classes: list[tuple[str, int, int, int]] = []
        tentative_rooms: list[tuple[object, int, int, int]] = []
        for _meeting in range(meetings):
            placement = None
            day_order = [day for day in range(1, 6) if day not in used_days] + list(range(1, 6))
            for day in day_order:
                for start in range(1, 9 - consecutive + 1):
                    periods = range(start, start + consecutive)
                    for room in candidates:
                        conflict = False
                        for week in weeks:
                            if any((task["teacher_id"], week, day, period) in teacher_busy for period in periods):
                                conflict = True
                            if any((class_name, week, day, period) in class_busy for class_name in classes for period in periods):
                                conflict = True
                            if any((room["classroom_id"], week, day, period) in room_busy for period in periods):
                                conflict = True
                            if conflict:
                                break
                        if not conflict:
                            placement = (day, start, room)
                            break
                    if placement:
                        break
                if placement:
                    break
            if not placement:
                chosen = []
                break
            chosen.append(placement)
            used_days.add(placement[0])
            day, start, room = placement
            for week in weeks:
                for period in range(start, start + consecutive):
                    teacher_busy.add((task["teacher_id"], week, day, period))
                    tentative_teacher.append((task["teacher_id"], week, day, period))
                    for class_name in classes:
                        class_busy.add((class_name, week, day, period))
                        tentative_classes.append((class_name, week, day, period))
                    room_busy.add((room["classroom_id"], week, day, period))
                    tentative_rooms.append((room["classroom_id"], week, day, period))

        if not chosen:
            for key in tentative_teacher:
                teacher_busy.discard(key)
            for key in tentative_classes:
                class_busy.discard(key)
            for key in tentative_rooms:
                room_busy.discard(key)
            failures.append({
                "task_id": task["task_id"], "course_name": task["course_name"],
                "reason": "no recurring conflict-free time and room pattern was found",
            })
            continue

        for meeting_index, (day, start, room) in enumerate(chosen, 1):
            if task["assigned_room"]:
                assigned_room_checks += 1
                if room["classroom_name"] == task["assigned_room"]:
                    assigned_room_hits += 1
            if task["assigned_room_type"]:
                room_type_checks += 1
                if room["classroom_type"] == task["assigned_room_type"]:
                    room_type_hits += 1
            if room["max_class_capacity"] and task["class_size"]:
                capacity_ratios.append(int(task["class_size"]) / int(room["max_class_capacity"]))
            for week in weeks:
                schedule.append({
                    "task_id": task["task_id"],
                    "academic_year_term": task["academic_year_term"],
                    "course_code": task["course_code"],
                    "course_name": task["course_name"],
                    "teacher_id": task["teacher_id"],
                    "teacher_name": task["teacher_name"],
                    "classes": classes,
                    "class_size": task["class_size"],
                    "week": week,
                    "day": day,
                    "period_start": start,
                    "period_end": start + consecutive - 1,
                    "meeting_index": meeting_index,
                    "campus": room["campus"],
                    "building": room["teaching_building"],
                    "classroom_id": room["classroom_id"],
                    "classroom_code": room["classroom_code"],
                    "classroom_name": room["classroom_name"],
                    "classroom_type": room["classroom_type"],
                    "classroom_capacity": room["max_class_capacity"],
                    "status": "scheduled",
                })

    scheduled_task_ids = {entry["task_id"] for entry in schedule}
    total_task_periods = sum(
        len(parse_week_pattern(task["week_hours"])[0]) * parse_week_pattern(task["week_hours"])[1]
        for task in tasks
    )
    scheduled_periods = sum(entry["period_end"] - entry["period_start"] + 1 for entry in schedule)
    room_slots = max(1, len(rooms) * 18 * 5 * 8)
    return {
        "metadata": {
            "generator": "scripts/generate_example_output.py",
            "source_scope": "individual pre-integration project component",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "deterministic": True,
            "days_per_week": 5,
            "periods_per_day": 8,
            "week_range": [1, 18],
            "adapter_note": (
                "The supplied SQL has master data and task-level settings but no scheduling "
                "session/configuration tables, so this offline adapter uses settings embedded "
                "in each schedule_task row."
            ),
        },
        "status": "success" if schedule else "failed",
        "summary": {
            "total_tasks": len(tasks),
            "scheduled_tasks": len(scheduled_task_ids),
            "failed_tasks": len(failures),
            "schedule_entries": len(schedule),
            "required_period_slots": total_task_periods,
            "scheduled_period_slots": scheduled_periods,
        },
        "fitness_scores": {
            "task_completion_rate": round(len(scheduled_task_ids) / max(1, len(tasks)), 6),
            "period_completion_rate": round(scheduled_periods / max(1, total_task_periods), 6),
            "assigned_room_match_rate": round(assigned_room_hits / max(1, assigned_room_checks), 6),
            "room_type_match_rate": round(room_type_hits / max(1, room_type_checks), 6),
            "average_capacity_utilization": round(sum(capacity_ratios) / max(1, len(capacity_ratios)), 6),
            "global_room_slot_utilization": round(scheduled_periods / room_slots, 6),
        },
        "validation": validate_schedule(schedule),
        "failed_task_details": failures,
        "schedule": sorted(schedule, key=lambda row: (row["week"], row["day"], row["period_start"], row["task_id"])),
    }


def validate_schedule(schedule: list[dict[str, object]]) -> dict[str, object]:
    teachers: set[tuple[object, int, int, int]] = set()
    classes: set[tuple[str, int, int, int]] = set()
    rooms: set[tuple[object, int, int, int]] = set()
    conflicts = defaultdict(int)
    capacity_violations = 0
    for entry in schedule:
        if int(entry["class_size"] or 0) > int(entry["classroom_capacity"] or 0):
            capacity_violations += 1
        for period in range(int(entry["period_start"]), int(entry["period_end"]) + 1):
            teacher_key = (entry["teacher_id"], entry["week"], entry["day"], period)
            room_key = (entry["classroom_id"], entry["week"], entry["day"], period)
            if teacher_key in teachers:
                conflicts["teacher"] += 1
            if room_key in rooms:
                conflicts["classroom"] += 1
            teachers.add(teacher_key)
            rooms.add(room_key)
            for class_name in entry["classes"]:
                class_key = (class_name, entry["week"], entry["day"], period)
                if class_key in classes:
                    conflicts["class"] += 1
                classes.add(class_key)
    return {
        "valid": not conflicts and capacity_violations == 0,
        "teacher_conflicts": conflicts["teacher"],
        "class_conflicts": conflicts["class"],
        "classroom_conflicts": conflicts["classroom"],
        "capacity_violations": capacity_violations,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=Path("example/input/smart_scheduler.sql"))
    parser.add_argument("--output", type=Path, default=Path("output/example_schedule.json"))
    args = parser.parse_args()

    sql = args.input.read_text(encoding="utf-8-sig")
    tasks = load_table(sql, "schedule_task", TASK_COLUMNS)
    rooms = load_table(sql, "classroom", ROOM_COLUMNS)
    if not tasks or not rooms:
        raise SystemExit("The SQL dump must contain schedule_task and classroom rows")
    result = generate(tasks, rooms)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), **result["summary"], "validation": result["validation"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
