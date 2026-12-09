#!/usr/bin/env python3
"""Validate data.json against schema/digest.schema.json.

Uses the stdlib only. Exits 0 when the 2026-12-10 digest is well formed:
mustKnow, tech, and skills each have 3 to 5 items, updatedAt in
Asia/Hong_Kong is on that edition date or later, and every local thumbnail exists.
politics is optional: missing or empty stays valid; a populated section has
3 to 9 items. boc is optional and stays off older editions. When present, hk
and apac each hold 0 to 3 items, and an empty part requires its note.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data.json"
SCHEMA_PATH = ROOT / "schema" / "digest.schema.json"
PAGE_PATH = ROOT / "index.html"

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UPDATED_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$")
ITEM_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
HTTPS_URL = re.compile(r"^https://\S+$")
LOCAL_IMAGE = re.compile(r"^assets/images/[a-z0-9][a-z0-9_-]*\.(jpg|jpeg|png|webp|svg)$")
SECTIONS = ("mustKnow", "tech", "skills")
REQUIRED_ROOT = ("edition", "asOf", "updatedAt", "title", "weekday", "intro", *SECTIONS)
ALLOWED_ROOT = (*REQUIRED_ROOT, "politics", "boc")
REQUIRED_ITEM = ("id", "title", "summary", "source", "url", "published")
OPTIONAL_ITEM = ("image", "imageAlt")
POLITICS_REGIONS = ("美國", "中國", "香港", "全球")
POLITICS_REQUIRED = ("id", "region", "title", "what", "why", "hkImpact", "published", "sources")
POLITICS_OPTIONAL = ("image", "imageAlt")
SOURCE_REQUIRED = ("name", "url")
BOC_KEYS = ("hk", "apac", "hkNote", "apacNote")
BOC_PARTS = ("hk", "apac")
BOC_REQUIRED = ("id", "title", "what", "why", "hkImpact", "published", "sources")
BOC_OPTIONAL = ("region", "image", "imageAlt")
BOC_ID = re.compile(r"^boc-[a-z0-9-]+$")
EDITION = "2026-12-10"
HK = ZoneInfo("Asia/Hong_Kong")


def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_json(path: Path) -> object:
    if not path.is_file():
        fail(f"missing {path.relative_to(ROOT)}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"{path.relative_to(ROOT)} is not valid JSON: {exc}")


def expect_object(value: object, label: str) -> dict:
    if not isinstance(value, dict):
        fail(f"{label} must be a JSON object")
    return value


def expect_nonempty_string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        fail(f"{label} must be a non-empty string")
    return value


def check_image(body: dict, label: str) -> None:
    has_image = "image" in body
    has_alt = "imageAlt" in body
    if has_image != has_alt:
        fail(f"{label} image and imageAlt must be set together")
    if not has_image:
        return

    image = expect_nonempty_string(body["image"], f"{label}.image")
    expect_nonempty_string(body["imageAlt"], f"{label}.imageAlt")
    if ".." in image or image.startswith(("/", "\\")):
        fail(f"{label}.image must stay inside assets/images or be an https URL")
    if LOCAL_IMAGE.fullmatch(image):
        path = ROOT / image
        if not path.is_file():
            fail(f"{label}.image file missing: {image}")
        return
    if HTTPS_URL.fullmatch(image):
        return
    fail(f"{label}.image must be an https URL or a file under assets/images")


def check_sources(sources: object, label: str) -> None:
    if not isinstance(sources, list) or not sources:
        fail(f"{label}.sources must be a non-empty array")
    for index, source in enumerate(sources, start=1):
        body = expect_object(source, f"{label}.sources[{index}]")
        extra = set(body) - set(SOURCE_REQUIRED)
        if extra:
            fail(f"{label}.sources[{index}] has unknown fields: {', '.join(sorted(extra))}")
        missing = [key for key in SOURCE_REQUIRED if key not in body]
        if missing:
            fail(f"{label}.sources[{index}] missing fields: {', '.join(missing)}")
        expect_nonempty_string(body["name"], f"{label}.sources[{index}].name")
        url = expect_nonempty_string(body["url"], f"{label}.sources[{index}].url")
        if not HTTPS_URL.fullmatch(url):
            fail(f"{label}.sources[{index}].url must be an https URL")


def check_politics_item(item: object, label: str, seen_ids: set[str]) -> None:
    body = expect_object(item, label)
    extra = set(body) - set(POLITICS_REQUIRED) - set(POLITICS_OPTIONAL)
    if extra:
        fail(f"{label} has unknown fields: {', '.join(sorted(extra))}")
    missing = [key for key in POLITICS_REQUIRED if key not in body]
    if missing:
        fail(f"{label} missing fields: {', '.join(missing)}")

    item_id = expect_nonempty_string(body["id"], f"{label}.id")
    if not ITEM_ID.fullmatch(item_id):
        fail(f"{label}.id must match {ITEM_ID.pattern}")
    if item_id in seen_ids:
        fail(f"duplicate id {item_id}")
    seen_ids.add(item_id)

    region = expect_nonempty_string(body["region"], f"{label}.region")
    if region not in POLITICS_REGIONS:
        fail(f"{label}.region must be one of {', '.join(POLITICS_REGIONS)}")
    expect_nonempty_string(body["title"], f"{label}.title")
    expect_nonempty_string(body["what"], f"{label}.what")
    expect_nonempty_string(body["why"], f"{label}.why")
    expect_nonempty_string(body["hkImpact"], f"{label}.hkImpact")
    published = expect_nonempty_string(body["published"], f"{label}.published")
    if not DATE.fullmatch(published):
        fail(f"{label}.published must be YYYY-MM-DD")
    check_sources(body["sources"], label)
    check_image(body, label)


def check_politics(section: object, seen_ids: set[str]) -> None:
    if not isinstance(section, list):
        fail("politics must be an array")
    count = len(section)
    if count not in (0,) and not 3 <= count <= 9:
        fail(f"politics must be empty or contain 3 to 9 items, found {count}")
    for index, item in enumerate(section, start=1):
        check_politics_item(item, f"politics[{index}]", seen_ids)


def check_item(item: object, label: str, seen_ids: set[str]) -> None:
    body = expect_object(item, label)
    extra = set(body) - set(REQUIRED_ITEM) - set(OPTIONAL_ITEM)
    if extra:
        fail(f"{label} has unknown fields: {', '.join(sorted(extra))}")
    missing = [key for key in REQUIRED_ITEM if key not in body]
    if missing:
        fail(f"{label} missing fields: {', '.join(missing)}")

    item_id = expect_nonempty_string(body["id"], f"{label}.id")
    if not ITEM_ID.fullmatch(item_id):
        fail(f"{label}.id must match {ITEM_ID.pattern}")
    if item_id in seen_ids:
        fail(f"duplicate id {item_id}")
    seen_ids.add(item_id)

    expect_nonempty_string(body["title"], f"{label}.title")
    expect_nonempty_string(body["summary"], f"{label}.summary")
    expect_nonempty_string(body["source"], f"{label}.source")

    url = expect_nonempty_string(body["url"], f"{label}.url")
    if not HTTPS_URL.fullmatch(url):
        fail(f"{label}.url must be an https URL")

    published = expect_nonempty_string(body["published"], f"{label}.published")
    if not DATE.fullmatch(published):
        fail(f"{label}.published must be YYYY-MM-DD")

    check_image(body, label)


def check_boc_item(item: object, label: str, seen_ids: set[str]) -> None:
    body = expect_object(item, label)
    extra = set(body) - set(BOC_REQUIRED) - set(BOC_OPTIONAL)
    if extra:
        fail(f"{label} has unknown fields: {', '.join(sorted(extra))}")
    missing = [key for key in BOC_REQUIRED if key not in body]
    if missing:
        fail(f"{label} missing fields: {', '.join(missing)}")

    item_id = expect_nonempty_string(body["id"], f"{label}.id")
    if not BOC_ID.fullmatch(item_id):
        fail(f"{label}.id must start with boc-")
    if item_id in seen_ids:
        fail(f"duplicate id {item_id}")
    seen_ids.add(item_id)

    expect_nonempty_string(body["title"], f"{label}.title")
    expect_nonempty_string(body["what"], f"{label}.what")
    expect_nonempty_string(body["why"], f"{label}.why")
    expect_nonempty_string(body["hkImpact"], f"{label}.hkImpact")
    published = expect_nonempty_string(body["published"], f"{label}.published")
    if not DATE.fullmatch(published):
        fail(f"{label}.published must be YYYY-MM-DD")
    if "region" in body:
        expect_nonempty_string(body["region"], f"{label}.region")
    check_sources(body["sources"], label)
    check_image(body, label)


def check_boc_part(body: dict, name: str, seen_ids: set[str]) -> None:
    note_key = f"{name}Note"
    if name in body:
        items = body[name]
        if not isinstance(items, list):
            fail(f"boc.{name} must be an array")
        if len(items) > 3:
            fail(f"boc.{name} must contain 0 to 3 items, found {len(items)}")
    else:
        items = []
    if not items:
        if note_key not in body:
            fail(f"boc.{note_key} is required when boc.{name} is empty")
        expect_nonempty_string(body[note_key], f"boc.{note_key}")
    elif note_key in body:
        expect_nonempty_string(body[note_key], f"boc.{note_key}")
    for index, item in enumerate(items, start=1):
        check_boc_item(item, f"boc.{name}[{index}]", seen_ids)


def check_boc(section: object, seen_ids: set[str]) -> None:
    body = expect_object(section, "boc")
    extra = set(body) - set(BOC_KEYS)
    if extra:
        fail(f"boc has unknown fields: {', '.join(sorted(extra))}")
    for name in BOC_PARTS:
        check_boc_part(body, name, seen_ids)


def check_data(data: object) -> None:
    root = expect_object(data, "data.json")
    extra = set(root) - set(ALLOWED_ROOT)
    if extra:
        fail(f"data.json has unknown fields: {', '.join(sorted(extra))}")
    missing = [key for key in REQUIRED_ROOT if key not in root]
    if missing:
        fail(f"data.json missing fields: {', '.join(missing)}")

    edition = expect_nonempty_string(root["edition"], "edition")
    as_of = expect_nonempty_string(root["asOf"], "asOf")
    updated_at = expect_nonempty_string(root["updatedAt"], "updatedAt")
    if not DATE.fullmatch(edition):
        fail("edition must be YYYY-MM-DD")
    if not DATE.fullmatch(as_of):
        fail("asOf must be YYYY-MM-DD")
    if edition != EDITION or as_of != EDITION:
        fail(f"edition and asOf must both be {EDITION}")
    if not UPDATED_AT.fullmatch(updated_at):
        fail("updatedAt must be YYYY-MM-DDTHH:MM:SS±HH:MM")
    try:
        stamp = datetime.fromisoformat(updated_at)
    except ValueError as exc:
        fail(f"updatedAt is not a timestamp: {exc}")
    hong_kong_day = stamp.astimezone(HK).date().isoformat()
    if hong_kong_day < edition:
        fail(f"updatedAt in Asia/Hong_Kong is {hong_kong_day}, before edition {edition}")

    expect_nonempty_string(root["title"], "title")
    expect_nonempty_string(root["weekday"], "weekday")
    expect_nonempty_string(root["intro"], "intro")

    seen_ids: set[str] = set()
    for name in SECTIONS:
        section = root[name]
        if not isinstance(section, list):
            fail(f"{name} must be an array")
        if not 3 <= len(section) <= 5:
            fail(f"{name} must contain 3 to 5 items, found {len(section)}")
        for index, item in enumerate(section, start=1):
            check_item(item, f"{name}[{index}]", seen_ids)

    if "politics" in root:
        check_politics(root["politics"], seen_ids)
    if "boc" in root:
        check_boc(root["boc"], seen_ids)


def check_schema_file(schema: object) -> None:
    body = expect_object(schema, "schema")
    if body.get("type") != "object":
        fail("schema root type must be object")
    required = body.get("required")
    if not isinstance(required, list) or tuple(required) != REQUIRED_ROOT:
        fail("schema required fields must match data.json")
    section = body.get("$defs", {}).get("section", {})
    if section.get("minItems") != 3 or section.get("maxItems") != 5:
        fail("schema sections must require 3 to 5 items")
    item = body.get("$defs", {}).get("item", {})
    dependent = item.get("dependentRequired")
    if dependent != {"image": ["imageAlt"], "imageAlt": ["image"]}:
        fail("schema must require image and imageAlt together")
    if "politics" in required:
        fail("politics must stay optional")
    props = expect_object(body.get("properties"), "schema.properties")
    politics = expect_object(props.get("politics"), "schema.properties.politics")
    options = politics.get("anyOf")
    if not isinstance(options, list) or len(options) != 2:
        fail("politics must allow an empty array or 3 to 9 items")
    empty, populated = options
    if empty.get("type") != "array" or empty.get("maxItems") != 0:
        fail("politics empty branch must allow only an empty array")
    if populated.get("minItems") != 3 or populated.get("maxItems") != 9:
        fail("politics must allow 3 to 9 items")
    defs = expect_object(body.get("$defs"), "schema.$defs")
    politics_item = expect_object(defs.get("politicsItem"), "politicsItem")
    if politics_item.get("required") != list(POLITICS_REQUIRED):
        fail("politics item required fields drifted")
    if politics_item.get("dependentRequired") != {"image": ["imageAlt"], "imageAlt": ["image"]}:
        fail("politics image and imageAlt must be set together")
    region = politics_item.get("properties", {}).get("region", {})
    if region.get("enum") != list(POLITICS_REGIONS):
        fail("politics region enum drifted")
    sources = politics_item.get("properties", {}).get("sources", {})
    if sources.get("type") != "array" or sources.get("minItems") != 1:
        fail("politics sources must be a non-empty array")
    source_link = expect_object(defs.get("sourceLink"), "sourceLink")
    if source_link.get("required") != list(SOURCE_REQUIRED):
        fail("politics source link must require name and url")
    if "boc" in required:
        fail("boc must stay optional")
    check_boc_schema(props, defs)


def check_boc_schema(props: dict, defs: dict) -> None:
    boc = expect_object(props.get("boc"), "schema.properties.boc")
    if boc.get("type") != "object" or boc.get("additionalProperties") is not False:
        fail("boc must be an object with no extra fields")
    boc_props = expect_object(boc.get("properties"), "boc.properties")
    for key in BOC_KEYS:
        if key not in boc_props:
            fail(f"boc schema missing {key}")
    for part in BOC_PARTS:
        part_schema = expect_object(boc_props.get(part), f"boc.{part}")
        if part_schema.get("type") != "array" or part_schema.get("maxItems") != 3:
            fail(f"boc.{part} must allow 0 to 3 items")
    for note in ("hkNote", "apacNote"):
        note_schema = expect_object(boc_props.get(note), f"boc.{note}")
        if note_schema.get("type") != "string" or note_schema.get("minLength") != 1:
            fail(f"boc.{note} must be a non-empty string")
    rules = boc.get("allOf")
    if not isinstance(rules, list) or len(rules) != 2:
        fail("boc must require a note when hk or apac is empty")
    boc_item = expect_object(defs.get("bocItem"), "bocItem")
    if boc_item.get("additionalProperties") is not False:
        fail("boc item must reject unknown fields")
    if boc_item.get("required") != list(BOC_REQUIRED):
        fail("boc item required fields drifted")
    if boc_item.get("dependentRequired") != {"image": ["imageAlt"], "imageAlt": ["image"]}:
        fail("boc image and imageAlt must be set together")
    item_id = boc_item.get("properties", {}).get("id", {})
    if item_id.get("pattern") != BOC_ID.pattern:
        fail("boc id pattern drifted")
    region = boc_item.get("properties", {}).get("region", {})
    if region.get("type") != "string" or region.get("minLength") != 1 or "enum" in region:
        fail("boc region must be free text")
    sources = boc_item.get("properties", {}).get("sources", {})
    if sources.get("type") != "array" or sources.get("minItems") != 1:
        fail("boc sources must be a non-empty array")


def check_page() -> None:
    if not PAGE_PATH.is_file():
        fail("missing index.html")
    html = PAGE_PATH.read_text(encoding="utf-8")
    required_bits = (
        'lang="zh-Hant-HK"',
        "Asia/Hong_Kong",
        "香港時間",
        "mustKnow",
        "tech",
        "skills",
        "politics",
        "boc",
        "全球政治",
        "中銀香港",
        "發生咩事",
        "點解重要",
        "對香港影響",
        "hkImpact",
        "一定要知",
        "打開原文",
    )
    missing = [bit for bit in required_bits if bit not in html]
    if missing:
        fail(f"index.html missing: {', '.join(missing)}")


def main() -> None:
    data = load_json(DATA_PATH)
    schema = load_json(SCHEMA_PATH)
    check_schema_file(schema)
    check_data(data)
    check_page()
    stamp = datetime.fromisoformat(data["updatedAt"]).astimezone(HK)
    politics_note = ""
    if isinstance(data, dict) and "politics" in data:
        politics = data["politics"]
        politics_note = f", politics={len(politics) if isinstance(politics, list) else '?'}"
    boc_note = ""
    if isinstance(data, dict) and isinstance(data.get("boc"), dict):
        hk = data["boc"].get("hk")
        apac = data["boc"].get("apac")
        hk_count = len(hk) if isinstance(hk, list) else 0
        apac_count = len(apac) if isinstance(apac, list) else 0
        boc_note = f", boc={hk_count}/{apac_count}"
    print(
        f"ok: {DATA_PATH.relative_to(ROOT)} edition {EDITION} "
        f"({', '.join(f'{name}={len(data[name])}' for name in SECTIONS)}{politics_note}{boc_note}) "
        f"updatedAt {stamp.strftime('%Y-%m-%d %H:%M')} HKT"
    )


if __name__ == "__main__":
    main()
