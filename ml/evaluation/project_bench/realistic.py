"""The ``realistic`` size profile: entities grow the way long-lived services do.

The default profile gives every entity the same thin layers (CRUD and a few helpers), so every file stays
under 80 lines. Real code bases are not like that (see :mod:`ml.evaluation.project_bench.sizes`: half the
measured files are over 170 lines, one in ten over 680). In a real service a few entities are central and
have grown a lot (per-field finders and setters, bulk operations, exports, audit trails, permissions...),
while others stayed small. This module adds that growth.

Each entity draws a *maturity* between 0 and 1 from a random generator seeded by the project and entity. Maturity
says how far it has grown: how many everyday columns it has picked up (``EXTRA_FIELDS``: notes, an owner,
a priority...; real records have many more columns than the catalogue's 3-6), the per-field features for a share of
its fields (field checks, setters, finders, summaries, rankings...), and the first few entity features of
``ENTITY_FEATURES`` (in the order services usually grow them: details, validation preview, reports, sorting, bulk
operations, exports, filter queries, ...). Every feature adds working code to the repository, service, routes,
model and tests, with docstrings in the house style (Google style in Python, JSDoc in JavaScript/TypeScript), and
every feature and route has a test that passes. The Beta shape of the maturity is the only number fitted, and it is
fitted to the measured file-length percentiles (:mod:`sizes`), not to any benchmark result.

Templates use ``@name@`` placeholders (see :func:`fill`), and ``@:type@`` for a TypeScript annotation that
JavaScript drops.
"""

from __future__ import annotations

import json
import math
import random
import re

NUMERIC = ("price", "quantity", "rating", "edition", "size", "duration")
SEARCHABLE = ("title", "name", "text", "email", "status")
SENSITIVE = ("password", "card")
KEEPS_VALUE = ("price", "quantity", "rating", "edition", "size", "email", "status", "color", "ip", "version",
               "card", "password", "import")
"""Field kinds whose value is stored as given (the service's prepare step does not reshape them)."""
QUERY_FOR_KIND = {"title": "world", "name": "lovelace", "text": "words", "email": "example", "status": "open"}
"""A word the stored sample value of each searchable kind contains (see generator.KIND_SAMPLES)."""

ENTITY_FEATURES = ("details", "check", "report", "sorting", "bulk", "export", "query", "completeness", "audit",
                   "import", "compare", "permissions", "cache", "events", "archive", "history", "duplicates")
"""Entity-level features in the order a service grows them; maturity m keeps the first round(m * len) of them."""

MATURITY_SHAPE = (0.9, 1.2)
"""Beta(a, b) parameters of the per-entity maturity: most entities modest, a few grown large. Chosen by a grid search
(a in 0.9-1.2, b in 1.0-1.6) for the smallest squared log error between the percentiles (25th to 99th) of the 18
projects of results v4 (3 languages x 3 sizes x seeds 1, 2) and sizes.MEASURED_PERCENTILES. Generated vs measured:
p25 79/79, p50 168/172, p75 355/385, p90 690/684, p95 915/1034, p99 1323/1549 lines."""

HELPER_MODULES = {
    "text": ("slugify", "truncate", "strip_tags", "escape_html", "word_count", "title_case", "levenshtein",
             "camel_to_snake", "snake_to_camel", "mask_email"),
    "collections": ("chunk", "unique", "group_by", "count_by", "invert_dict", "deep_merge", "pick", "omit",
                    "deep_get", "flatten_dict"),
    "validation": ("is_valid_email", "luhn", "is_ipv4", "clamp"),
    "formatting": ("format_duration", "parse_duration", "human_size", "percent", "roman", "hex_to_rgb", "median",
                   "semver_compare"),
    "web": ("parse_query", "build_query", "parse_csv_line"),
}
"""In a realistic project general-purpose helpers live together in a few utility modules, not one per file."""


EXTRA_FIELDS = (("internal_notes", "text"), ("owner_email", "email"), ("priority", "rating"), ("labels", "tags"),
                ("discount", "price"), ("stock_level", "quantity"), ("accent_color", "color"), ("last_ip", "ip"),
                ("attachment_size", "size"), ("review_status", "status"), ("sla", "duration"), ("revision", "edition"))
"""Columns records pick up as a service matures (notes, an owner, a priority...). None is a title or name, so the
field that identifies a record never changes, and none repeats a kind whose service function is named by kind."""

EXTRA_FIELD_SHARE = 0.75
"""A fully mature entity has picked up this share of EXTRA_FIELDS."""


# Input: fields (list[tuple[str, str]]), level (float), rng (random.Random)
# Output: list[tuple[str, str]]
# Processing: The entity's fields plus the extra columns its maturity has added, in a seeded order.
# Changed by: Claude
# Date: 2026-12-21
def with_extra_fields(fields: list[tuple[str, str]], level: float, rng: random.Random) -> list[tuple[str, str]]:
    pool = [extra for extra in EXTRA_FIELDS if extra[0] not in dict(fields)]
    rng.shuffle(pool)
    return list(fields) + pool[:round(level * EXTRA_FIELD_SHARE * len(EXTRA_FIELDS))]


# Input: key (str)
# Output: str
# Processing: The utility module a helper belongs to in the realistic profile.
# Changed by: Claude
# Date: 2026-12-21
def helper_module(key: str) -> str:
    return next((name for name, keys in HELPER_MODULES.items() if key in keys), "misc")


# Input: rng (random.Random)
# Output: float
# Processing: One entity's maturity, drawn from the fitted Beta distribution.
# Changed by: Claude
# Date: 2026-12-21
def maturity(rng: random.Random) -> float:
    return rng.betavariate(*MATURITY_SHAPE)


# Input: template (str), values (dict), ts (bool)
# Output: str
# Processing: Replace @name@ placeholders with values, and @:type@ with a TypeScript annotation or nothing.
# Changed by: Claude
# Date: 2026-12-21
def fill(template: str, values: dict, ts: bool = False) -> str:
    text = re.sub(r"@:(?! )([^@\n]+)@", lambda m: f": {m.group(1)}" if ts else "", template)
    return re.sub(r"@([A-Za-z_][A-Za-z_0-9]*)@", lambda m: str(values[m.group(1)]), text)


# Input: text (str)
# Output: str
# Processing: snake_case to PascalCase.
# Changed by: Claude
# Date: 2026-12-21
def _pascal(text: str) -> str:
    return "".join(p.title() for p in text.split("_"))


# Input: text (str)
# Output: str
# Processing: snake_case to camelCase.
# Changed by: Claude
# Date: 2026-12-21
def _camel(text: str) -> str:
    head, *rest = text.split("_")
    return head + "".join(p.title() for p in rest)


# Input: entity (str), ents (str), fields (list[tuple[str, str]]), search_field (str), level (float)
# Output: dict
# Processing: What an entity has grown: its per-field and entity features, and the placeholder values.
# Changed by: Claude
# Date: 2026-12-21
def plan(entity: str, ents: str, fields: list[tuple[str, str]], search_field: str, level: float) -> dict:
    kinds = dict(fields)
    grown = fields[:max(1, math.ceil(level * len(fields)))] if level > 0.05 else []
    features = list(ENTITY_FEATURES[:round(level * len(ENTITY_FEATURES))])
    return {
        "fields": grown, "features": features, "kinds": kinds, "sf": search_field,
        "values": {"e": entity, "E": _pascal(entity), "ents": ents, "Ents": _pascal(ents), "w": entity.replace("_", " "),
                   "ws": ents.replace("_", " "), "sf": search_field, "Sf": _pascal(search_field),
                   "sfw": search_field.replace("_", " "), "ce": _camel(entity), "cents": _camel(ents),
                   "base": "/" + ents.replace("_", "-"), "private": json.dumps([f for f, k in fields if k in SENSITIVE]),
                   "required": json.dumps([f for f, k in fields if k in ("title", "name")]),
                   "names": json.dumps([f for f, _ in fields]),
                   "numbers": json.dumps([f for f, k in fields if k in NUMERIC]),
                   "lists": json.dumps([f for f, k in fields if k == "tags"]),
                   "sortable": json.dumps([f for f, k in fields if k not in SENSITIVE and k != "tags"])},
    }


# Input: values (dict), field (str)
# Output: dict
# Processing: The placeholder values with one field's names added.
# Changed by: Claude
# Date: 2026-12-21
def _with_field(values: dict, field: str) -> dict:
    return {**values, "f": field, "F": _pascal(field), "cf": _camel(field), "fw": field.replace("_", " ")}


# Input: kind (str), entity (str)
# Output: object
# Processing: A second valid value for a field kind (the generator's unique sample).
# Changed by: Claude
# Date: 2026-12-21
def _other_value(kind: str, entity: str):
    from ml.evaluation.project_bench.generator import unique_value

    return unique_value(kind, entity)


# Input: fields (list[tuple[str, str]])
# Output: tuple[str, object] | None
# Processing: A field and a value that breaks one of the model's rules, to test refusals.
# Changed by: Claude
# Date: 2026-12-21
def _bad_value(fields: list[tuple[str, str]]):
    for f, k in fields:
        if k in ("title", "name"):
            return f, ""
    for f, k in fields:
        if k in ("price", "quantity"):
            return f, -1
        if k == "email":
            return f, "not-an-email"
        if k == "rating":
            return f, 9
    return None


# ============================================================================ Python

PY_MODEL = '''
    def __str__(self):
        """A short label for logs and admin lists."""
        return f"@E@ #{self.id}: {self.@sf@}"

    def public_dict(self):
        """The record as it may be shown: private fields (passwords, card numbers) left out.

        Returns:
            A dict of field name to value.
        """
        return {k: v for k, v in asdict(self).items() if k not in PRIVATE_FIELDS}

    def missing_fields(self):
        """The fields that have no value yet, in declaration order.

        Returns:
            A list of field names; empty when the record is complete.
        """
        return [name for name in FIELDS if getattr(self, name) in (None, "", [])]

    def differences(self, other):
        """The fields whose values differ between this record and another one.

        Args:
            other: another @E@.

        Returns:
            A dict of field name to (this value, other value).
        """
        return {name: (getattr(self, name), getattr(other, name)) for name in FIELDS
                if getattr(self, name) != getattr(other, name)}

    def copy_with(self, **changes):
        """A new record with some fields changed; this one is left alone."""
        return type(self).from_dict(dict(asdict(self), **changes))
'''

PY_MODEL_TAIL = '''
PRIVATE_FIELDS = @private@
"""Fields never shown in API answers or exports."""

REQUIRED_FIELDS = @required@
"""Fields a @w@ cannot be stored without."""
'''

PY_REPO_FIELD = {
    "find": '''

def find_by_@f@(value):
    """Every @w@ whose @fw@ equals ``value``.

    Args:
        value: the @fw@ to look for.

    Returns:
        A list of @E@ records, possibly empty.
    """
    return find(@f@=value)''',
    "count": '''

def count_by_@f@(value):
    """How many @ws@ have exactly this @fw@.

    Args:
        value: the @fw@ to count.

    Returns:
        The number of matching rows.
    """
    return len(DB.table(TABLE).where(@f@=value))''',
    "order": '''

def order_by_@f@(descending=False, limit=None):
    """All @ws@ sorted by @fw@; rows without one come last.

    Args:
        descending: largest first when true.
        limit: keep only this many, or all of them when None.

    Returns:
        A list of @E@ records.
    """
    rows = DB.table(TABLE).all()
    present = sorted((row for row in rows if row.get("@f@") is not None), key=lambda row: row["@f@"],
                     reverse=descending)
    missing = [row for row in rows if row.get("@f@") is None]
    chosen = present + missing
    if limit is not None:
        chosen = chosen[:limit]
    return [@E@.from_dict(row) for row in chosen]''',
    "distinct": '''

def distinct_@f@_values():
    """Each @fw@ in use, once, in the order it was first stored.

    Returns:
        A list of values; empty values are left out.
    """
    seen = []
    for row in DB.table(TABLE).all():
        value = row.get("@f@")
        if value not in (None, "") and value not in seen:
            seen.append(value)
    return seen''',
    "contains": '''

def with_@f@_containing(value):
    """The @ws@ whose @fw@ list includes ``value``.

    Args:
        value: one entry of the list.

    Returns:
        A list of @E@ records.
    """
    return [@E@.from_dict(row) for row in DB.table(TABLE).all() if value in (row.get("@f@") or [])]''',
}

PY_REPO_FEATURE = {
    "details": '''

def count():
    """How many @ws@ are stored."""
    return len(DB.table(TABLE).all())


def exists(@e@_id):
    """Whether a @w@ with this id is stored.

    Args:
        @e@_id: the id to look up.

    Returns:
        True or False; never raises NotFound.
    """
    return any(row["id"] == @e@_id for row in DB.table(TABLE).all())


def get_many(ids):
    """The @ws@ with these ids, in the order given, skipping ids that are not stored.

    Args:
        ids: an iterable of ids.

    Returns:
        A list of @E@ records.
    """
    rows = {row["id"]: row for row in DB.table(TABLE).all()}
    return [@E@.from_dict(rows[i]) for i in ids if i in rows]


def first(**conditions):
    """The first @w@ matching every condition, or None."""
    rows = DB.table(TABLE).where(**conditions)
    return @E@.from_dict(rows[0]) if rows else None


def rows_window(offset=0, limit=20):
    """A slice of the @ws@ in storage order, for cursor-style paging.

    Args:
        offset: how many rows to skip.
        limit: how many rows to return at most.

    Returns:
        A list of @E@ records.
    """
    rows = sorted(DB.table(TABLE).all(), key=lambda row: row["id"])
    return [@E@.from_dict(row) for row in rows[offset:offset + limit]]''',
    "bulk": '''

def add_many(items):
    """Store several @ws@ at once.

    Args:
        items: @E@ records that are already valid.

    Returns:
        The stored records, with their ids.
    """
    return [add(item) for item in items]


def update_where(changes, **conditions):
    """Apply the same changes to every @w@ matching the conditions.

    Args:
        changes: field name to new value.
        **conditions: field name to the value it must have.

    Returns:
        How many rows changed.
    """
    rows = DB.table(TABLE).where(**conditions)
    for row in rows:
        DB.table(TABLE).update(row["id"], changes)
    return len(rows)


def remove_where(**conditions):
    """Delete every @w@ matching the conditions.

    Returns:
        How many rows were deleted.
    """
    rows = DB.table(TABLE).where(**conditions)
    for row in rows:
        DB.table(TABLE).delete(row["id"])
    return len(rows)''',
    "archive": '''

ARCHIVE = TABLE + "_archive"


def move_to_archive(@e@_id):
    """Move a @w@ out of the live table into the archive.

    Args:
        @e@_id: the @w@ to archive.

    Returns:
        The id of the archived copy.

    Raises:
        NotFound: when there is no such @w@.
    """
    row = DB.table(TABLE).get(@e@_id)
    DB.table(TABLE).delete(@e@_id)
    stored = DB.table(ARCHIVE).insert(dict(row, original_id=row["id"]))
    return stored["id"]


def archived_rows():
    """Every archived @w@, as stored (with its original id)."""
    return DB.table(ARCHIVE).all()


def restore_from_archive(archive_id):
    """Put an archived @w@ back in the live table. It gets a new id.

    Args:
        archive_id: the id returned by move_to_archive.

    Returns:
        The restored @E@.
    """
    row = DB.table(ARCHIVE).get(archive_id)
    DB.table(ARCHIVE).delete(archive_id)
    data = {k: v for k, v in row.items() if k not in ("id", "original_id")}
    return add(@E@.from_dict(data))''',
    "history": '''

HISTORY = TABLE + "_history"


def save_version(@e@_id, row):
    """Keep a copy of a @w@ as it was before a change.

    Args:
        @e@_id: which @w@.
        row: its fields before the change.
    """
    DB.table(HISTORY).insert({"@e@_id": @e@_id, "row": dict(row)})


def versions(@e@_id):
    """Earlier versions of a @w@, oldest first.

    Returns:
        A list of dicts of fields.
    """
    return [entry["row"] for entry in DB.table(HISTORY).where(@e@_id=@e@_id)]''',
}

PY_SERVICE_FIELD = {
    "set": '''

def set_@f@(@e@_id, value):
    """Change only the @fw@ of one @w@.

    The value goes through the same cleaning and validation as a full update.

    Args:
        @e@_id: which @w@.
        value: the new @fw@.

    Returns:
        The updated @E@.

    Raises:
        ValidationError: when the new value breaks a rule.
        NotFound: when there is no such @w@.
    """
    return change(@e@_id, {"@f@": value})''',
    "clear": '''

def clear_@f@(@e@_id):
    """Remove the @fw@ of one @w@ (it is optional).

    Returns:
        The updated @E@.
    """
    return change(@e@_id, {"@f@": None})''',
    "numeric": '''

def @f@_summary():
    """Count, smallest, largest, total and mean @fw@ over all @ws@.

    Returns:
        A dict; every value but the count is None when no @w@ has a @fw@.
    """
    values = [item.@f@ for item in repository.all_@ents@() if item.@f@ is not None]
    if not values:
        return {"count": 0, "min": None, "max": None, "total": None, "mean": None}
    total = sum(values)
    return {"count": len(values), "min": min(values), "max": max(values), "total": total,
            "mean": total / len(values)}


def with_@f@_between(low=None, high=None):
    """The @ws@ whose @fw@ lies between two bounds, both included.

    Args:
        low: the smallest @fw@ to keep, or None for no lower bound.
        high: the largest @fw@ to keep, or None for no upper bound.

    Returns:
        A list of @E@ records.
    """
    found = []
    for item in repository.all_@ents@():
        value = item.@f@
        if value is None:
            continue
        if low is not None and value < low:
            continue
        if high is not None and value > high:
            continue
        found.append(item)
    return found''',
    "search": '''

def search_@f@(query, limit=20):
    """The @ws@ whose @fw@ contains the query, ignoring case.

    Args:
        query: the text to look for.
        limit: the most results to return.

    Returns:
        A list of @E@ records, best (shortest) matches first.
    """
    needle = (query or "").strip().lower()
    if not needle:
        return []
    found = [item for item in repository.all_@ents@() if needle in str(item.@f@ or "").lower()]
    found.sort(key=lambda item: len(str(item.@f@ or "")))
    return found[:limit]''',
    "tags": '''

def add_@f@_entry(@e@_id, value):
    """Add one entry to a @w@'s @fw@ (no duplicates).

    Returns:
        The updated @E@.
    """
    current = list(repository.get(@e@_id).@f@ or [])
    if value not in current:
        current.append(value)
    return change(@e@_id, {"@f@": current})


def remove_@f@_entry(@e@_id, value):
    """Remove one entry from a @w@'s @fw@, if it is there.

    Returns:
        The updated @E@.
    """
    current = [entry for entry in repository.get(@e@_id).@f@ or [] if entry != value]
    return change(@e@_id, {"@f@": current})


def @f@_counts():
    """How many @ws@ carry each @fw@ entry, most used first.

    Returns:
        A list of (entry, count) pairs.
    """
    counts = {}
    for item in repository.all_@ents@():
        for entry in item.@f@ or []:
            counts[entry] = counts.get(entry, 0) + 1
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))''',
    "status": '''

ALLOWED_@F@ = {"open": ("done", "cancelled"), "done": (), "cancelled": ("open",)}
"""Which @fw@ a @w@ may move to from each @fw@."""


def transition_@f@(@e@_id, new_value):
    """Move a @w@ to a new @fw@, if the move is allowed.

    Args:
        @e@_id: which @w@.
        new_value: the @fw@ to move to.

    Returns:
        The updated @E@.

    Raises:
        ValidationError: when the move is not allowed from the current @fw@.
    """
    current = repository.get(@e@_id).@f@
    if current is not None and new_value not in ALLOWED_@F@.get(current, ()):
        raise ValidationError("cannot change @fw@", {"@f@": f"{current} -> {new_value} is not allowed"})
    return change(@e@_id, {"@f@": new_value})''',
}

PY_SERVICE_FEATURE = {
    "details": '''

def details(@e@_id):
    """One @w@ by id.

    Raises:
        NotFound: when there is no such @w@.
    """
    return repository.get(@e@_id)''',
    "check": '''

def check(data):
    """What is wrong with a @w@ payload, without storing anything.

    Args:
        data: the payload a client would send.

    Returns:
        A dict of field name to problem; empty when the payload is valid.
    """
    try:
        @E@.from_dict(prepare(data)).validate()
    except ValidationError as error:
        return dict(error.details)
    return {}''',
    "report": '''

def report():
    """An overview of all @ws@: how many, and how often each field is filled in.

    Returns:
        A dict with "total" and "filled" (field name to count).
    """
    items = repository.all_@ents@()
    filled = {name: sum(1 for item in items if getattr(item, name) not in (None, "", [])) for name in FIELDS}
    return {"total": len(items), "filled": filled}''',
    "bulk": '''

def create_many(rows):
    """Create several @ws@, keeping going past the ones that fail.

    Args:
        rows: payloads, as create() takes them.

    Returns:
        A dict with "created" (the new records) and "errors" (index and error of each failure).
    """
    created, errors = [], []
    for index, row in enumerate(rows):
        try:
            created.append(create(row))
        except AppError as error:
            errors.append({"index": index, "error": error.to_dict()})
    return {"created": created, "errors": errors}


def delete_many(ids):
    """Delete several @ws@; ids that are not stored are reported, not raised.

    Returns:
        A dict with "deleted" and "missing" id lists.
    """
    deleted, missing = [], []
    for @e@_id in ids:
        try:
            delete(@e@_id)
            deleted.append(@e@_id)
        except NotFound:
            missing.append(@e@_id)
    return {"deleted": deleted, "missing": missing}''',
    "export": '''

def export_rows():
    """Every @w@ as a plain dict without private fields, for exports and backups."""
    return [item.public_dict() for item in repository.all_@ents@()]


def export_csv():
    """Every @w@ as CSV text with a header row; private fields are left out.

    Returns:
        The CSV text.
    """
    rows = export_rows()
    columns = ["id"] + [name for name in FIELDS if name not in PRIVATE_FIELDS]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: ";".join(map(str, v)) if isinstance(v, list) else v for k, v in row.items()})
    return buffer.getvalue()''',
    "completeness": '''

def missing_fields(@e@_id):
    """The fields one @w@ still lacks."""
    return repository.get(@e@_id).missing_fields()


def completeness(@e@_id):
    """How complete one @w@ is, as a whole percentage of its fields filled in."""
    missing = len(missing_fields(@e@_id))
    return round(100 * (len(FIELDS) - missing) / len(FIELDS))


def least_complete(limit=10):
    """The @ws@ with the most missing fields first, for a clean-up list.

    Returns:
        A list of (id, completeness) pairs.
    """
    scored = [(item.id, completeness(item.id)) for item in repository.all_@ents@()]
    scored.sort(key=lambda pair: (pair[1], pair[0]))
    return scored[:limit]''',
    "audit": '''

AUDIT = []
"""Every logged change, oldest first: (action, id, details)."""


def record_event(action, @e@_id, details=None):
    """Write one entry to the audit log."""
    AUDIT.append({"action": action, "id": @e@_id, "details": details or {}})


def audit_trail(@e@_id=None):
    """The audit entries for one @w@, or all of them.

    Args:
        @e@_id: which @w@, or None for every entry.

    Returns:
        A list of audit entries, oldest first.
    """
    return [entry for entry in AUDIT if @e@_id is None or entry["id"] == @e@_id]


def create_logged(data):
    """create(), and record it in the audit log."""
    item = create(data)
    record_event("create", item.id)
    return item


def change_logged(@e@_id, data):
    """change(), and record which fields it touched in the audit log."""
    item = change(@e@_id, data)
    record_event("change", @e@_id, {"fields": sorted(data)})
    return item


def delete_logged(@e@_id):
    """delete(), and record it in the audit log."""
    delete(@e@_id)
    record_event("delete", @e@_id)''',
    "compare": '''

def differences(first_id, second_id):
    """The fields whose values differ between two @ws@.

    Returns:
        A dict of field name to (first value, second value).
    """
    return repository.get(first_id).differences(repository.get(second_id))


def duplicate(@e@_id, **changes):
    """Store a copy of a @w@ with some fields changed (the @sfw@ must differ).

    Returns:
        The new @E@.

    Raises:
        Conflict: when the copy's @sfw@ is already taken.
    """
    data = repository.get(@e@_id).to_dict()
    data.pop("id", None)
    data.update(changes)
    return create(data)''',
    "permissions": '''


class Forbidden(AppError):
    """The user may not do this to a @w@."""

    status = 403


EDIT_ROLES = ("admin", "editor")
"""Roles that may change any @w@."""


def can_view(user, item):
    """Whether a user may see a @w@: everyone signed in may."""
    return bool(user) and item is not None


def can_change(user, item):
    """Whether a user may change a @w@: editors and admins, or its owner.

    Args:
        user: a dict with "role" and "id".
        item: the @E@.
    """
    if not user:
        return False
    return user.get("role") in EDIT_ROLES or getattr(item, "owner_id", None) == user.get("id")


def change_as(user, @e@_id, data):
    """change(), but only for a user allowed to make it.

    Raises:
        Forbidden: when can_change() says no.
    """
    if not can_change(user, repository.get(@e@_id)):
        raise Forbidden("not allowed to change this @w@", {"role": (user or {}).get("role")})
    return change(@e@_id, data)''',
    "events": '''

LISTENERS = {}
"""Event name to the functions called when it happens."""


def on(event, listener):
    """Call ``listener(payload)`` every time ``event`` happens."""
    LISTENERS.setdefault(event, []).append(listener)


def off(event, listener):
    """Stop calling a listener; unknown listeners are ignored."""
    if listener in LISTENERS.get(event, []):
        LISTENERS[event].remove(listener)


def emit(event, payload):
    """Call every listener of an event, in the order they were added.

    Returns:
        How many listeners were called.
    """
    listeners = list(LISTENERS.get(event, []))
    for listener in listeners:
        listener(payload)
    return len(listeners)


def create_and_notify(data):
    """create(), then tell the "created" listeners."""
    item = create(data)
    emit("created", item)
    return item''',
    "archive": '''

def archive(@e@_id):
    """Take a @w@ out of listings but keep it, so it can be restored.

    Returns:
        The archive id.
    """
    return repository.move_to_archive(@e@_id)


def archived():
    """Every archived @w@."""
    return repository.archived_rows()


def restore(archive_id):
    """Bring an archived @w@ back. It gets a new id.

    Raises:
        Conflict: when another @w@ took its @sfw@ in the meantime.
    """
    row = next((r for r in repository.archived_rows() if r["id"] == archive_id), None)
    if row and repository.find_by_@sf@(row.get("@sf@")):
        raise Conflict("@w@ already exists", {"@sf@": row.get("@sf@")})
    return repository.restore_from_archive(archive_id)''',
    "history": '''

def change_tracked(@e@_id, data):
    """change(), keeping the earlier version so it can be looked at or brought back."""
    repository.save_version(@e@_id, repository.get(@e@_id).to_dict())
    return change(@e@_id, data)


def versions(@e@_id):
    """Earlier versions of a @w@, oldest first."""
    return repository.versions(@e@_id)


def revert(@e@_id, index=-1):
    """Bring back an earlier version of a @w@ (by default the last one).

    Raises:
        NotFound: when there is no such version.
    """
    earlier = repository.versions(@e@_id)
    if not earlier or not -len(earlier) <= index < len(earlier):
        raise NotFound("no such version", {"index": index})
    data = {k: v for k, v in earlier[index].items() if k != "id"}
    return change_tracked(@e@_id, data)''',
    "duplicates": '''

def find_duplicates():
    """@E@ records whose @sfw@ is the same once case and spaces are ignored.

    Returns:
        A dict of normalised @sfw@ to the ids sharing it (only groups of two or more).
    """
    groups = {}
    for item in repository.all_@ents@():
        key = " ".join(str(item.@sf@ or "").lower().split())
        groups.setdefault(key, []).append(item.id)
    return {key: ids for key, ids in groups.items() if len(ids) > 1}


def merge(keep_id, drop_id):
    """Fold one @w@ into another: fill the kept one's empty fields, then delete the other.

    Returns:
        The kept @E@.
    """
    kept, dropped = repository.get(keep_id), repository.get(drop_id)
    fills = {name: getattr(dropped, name) for name in FIELDS
             if getattr(kept, name) in (None, "", []) and getattr(dropped, name) not in (None, "", [])}
    delete(drop_id)
    return change(keep_id, fills) if fills else kept''',
}

PY_ROUTE_FIELD = {
    "set": ('''

def set_@e@_@f@(request, @e@_id):
    """PUT @base@/<id>/@f@ with body {"value": ...}: change one field."""
    value = (request.get("body") or {}).get("value")
    return handle(lambda: (200, to_api(service.set_@f@(@e@_id, value).to_dict())))''',
            '("PUT", BASE + "/<id>/@f@", set_@e@_@f@)'),
    "numeric": ('''

def @e@_@f@_summary(request):
    """GET @base@/stats/@f@: count, smallest, largest, total and mean @fw@."""
    return 200, service.@f@_summary()


def @e@_@f@_range(request):
    """GET @base@/range/@f@?low=..&high=..: the @ws@ with a @fw@ in that range."""
    params = parse_query(request.get("query", ""))
    low = float(params["low"]) if params.get("low") not in (None, "") else None
    high = float(params["high"]) if params.get("high") not in (None, "") else None
    items = service.with_@f@_between(low, high)
    return 200, {"items": [to_api(item.to_dict()) for item in items]}''',
                '("GET", BASE + "/stats/@f@", @e@_@f@_summary),\n    ("GET", BASE + "/range/@f@", @e@_@f@_range)'),
    "search": ('''

def search_@e@_@f@(request):
    """GET @base@/search/@f@?q=..: the @ws@ whose @fw@ contains q."""
    params = parse_query(request.get("query", ""))
    limit = int(params.get("limit") or 20)
    items = service.search_@f@(params.get("q", ""), limit)
    return 200, {"items": [to_api(item.to_dict()) for item in items]}''',
               '("GET", BASE + "/search/@f@", search_@e@_@f@)'),
    "tags": ('''

def @e@_@f@_counts(request):
    """GET @base@/counts/@f@: how often each @fw@ entry is used."""
    return 200, {"counts": [{"value": value, "count": n} for value, n in service.@f@_counts()]}''',
             '("GET", BASE + "/counts/@f@", @e@_@f@_counts)'),
    "status": ('''

def transition_@e@_@f@(request, @e@_id):
    """POST @base@/<id>/@f@ with body {"to": ...}: move to another @fw@."""
    target = (request.get("body") or {}).get("to")
    return handle(lambda: (200, to_api(service.transition_@f@(@e@_id, target).to_dict())))''',
               '("POST", BASE + "/<id>/@f@", transition_@e@_@f@)'),
}

PY_ROUTE_FEATURE = {
    "details": ('''

def get_@e@(request, @e@_id):
    """GET @base@/<id>: one @w@."""
    return handle(lambda: (200, to_api(service.details(@e@_id).to_dict())))''',
                '("GET", BASE + "/<id>", get_@e@)'),
    "check": ('''

def check_@e@(request):
    """POST @base@/check: what is wrong with a payload, without storing it."""
    problems = service.check(from_api(request.get("body") or {}, FIELDS))
    return (200 if not problems else 422), {"problems": problems}''',
              '("POST", BASE + "/check", check_@e@)'),
    "report": ('''

def @e@_report(request):
    """GET @base@/report: totals and how often each field is filled in."""
    return 200, service.report()''',
               '("GET", BASE + "/report", @e@_report)'),
    "bulk": ('''

def create_@ents@_in_bulk(request):
    """POST @base@/bulk with body {"items": [...]}: create several, reporting failures."""
    rows = [from_api(row, FIELDS) for row in (request.get("body") or {}).get("items", [])]
    result = service.create_many(rows)
    status = 201 if not result["errors"] else 207
    return status, {"created": [to_api(item.to_dict()) for item in result["created"]], "errors": result["errors"]}''',
             '("POST", BASE + "/bulk", create_@ents@_in_bulk)'),
    "export": ('''

def export_@ents@(request):
    """GET @base@/export: every @w@ as CSV."""
    return 200, {"csv": service.export_csv()}''',
               '("GET", BASE + "/export", export_@ents@)'),
    "completeness": ('''

def @e@_completeness(request, @e@_id):
    """GET @base@/<id>/completeness: how complete one @w@ is and what it lacks."""
    return handle(lambda: (200, {"percent": service.completeness(@e@_id), "missing": service.missing_fields(@e@_id)}))''',
                     '("GET", BASE + "/<id>/completeness", @e@_completeness)'),
    "audit": ('''

def @e@_audit(request, @e@_id):
    """GET @base@/<id>/audit: the audit entries of one @w@."""
    return 200, {"entries": service.audit_trail(@e@_id)}''',
              '("GET", BASE + "/<id>/audit", @e@_audit)'),
    "archive": ('''

def archive_@e@(request, @e@_id):
    """POST @base@/<id>/archive: archive one @w@."""
    return handle(lambda: (200, {"archive_id": service.archive(@e@_id)}))''',
                '("POST", BASE + "/<id>/archive", archive_@e@)'),
    "history": ('''

def @e@_versions(request, @e@_id):
    """GET @base@/<id>/versions: earlier versions of one @w@."""
    return 200, {"versions": [to_api(row) for row in service.versions(@e@_id)]}''',
                '("GET", BASE + "/<id>/versions", @e@_versions)'),
    "duplicates": ('''

def @e@_duplicates(request):
    """GET @base@/duplicates: groups of @ws@ that look like the same one."""
    return 200, {"groups": service.find_duplicates()}''',
                   '("GET", BASE + "/duplicates", @e@_duplicates)'),
}

PY_TEST_HEAD = '''


def _unique(n):
    """A @sfw@ no other test in this file uses."""
    return @unique@


def _new(n, **changes):
    """Create a @w@ with its own @sfw@."""
    data = dict(SAMPLE, **changes)
    data["@sf@"] = _unique(n)
    return service.create(data)'''

PY_TEST_FIELD = {
    "set": '''


def test_set_@f@():
    item = _new(@n@)
    updated = service.set_@f@(item.id, @value@)
    @assert_set@''',
    "clear": '''


def test_clear_@f@():
    item = _new(@n@)
    assert service.clear_@f@(item.id).@f@ is None''',
    "numeric": '''


def test_@f@_summary_and_range():
    _new(@n@)
    summary = service.@f@_summary()
    assert summary["count"] >= 1 and summary["min"] <= summary["mean"] <= summary["max"]
    assert service.with_@f@_between(summary["min"], summary["max"])
    assert service.with_@f@_between(summary["max"] + 1, None) == []''',
    "search": '''


def test_search_@f@():
    item = _new(@n@)
    assert item.id in [found.id for found in service.search_@f@("@query@", limit=1000)]
    assert service.search_@f@("") == []''',
    "tags": '''


def test_@f@_entries():
    item = _new(@n@)
    assert "extra" in service.add_@f@_entry(item.id, "extra").@f@
    assert "extra" not in service.remove_@f@_entry(item.id, "extra").@f@
    assert service.@f@_counts()''',
    "status": '''


def test_transition_@f@():
    item = _new(@n@, @f@="open")
    assert service.transition_@f@(item.id, "done").@f@ == "done"
    with pytest.raises(ValidationError):
        service.transition_@f@(item.id, "open")''',
}

PY_TEST_FEATURE = {
    "details": '''


def test_details():
    item = _new(@n@)
    assert service.details(item.id).id == item.id
    with pytest.raises(NotFound):
        service.details(10 ** 9)''',
    "check": '''


def test_check():
    assert service.check(dict(SAMPLE)) == {}
    @check_bad@''',
    "report": '''


def test_report():
    _new(@n@)
    summary = service.report()
    assert summary["total"] >= 1 and set(summary["filled"]) == set(FIELDS)''',
    "bulk": '''


def test_create_and_delete_many():
    result = service.create_many([dict(SAMPLE, @sf@=_unique(@n@)), @bulk_bad@])
    assert len(result["created"]) == 1 and len(result["errors"]) == @bulk_errors@
    gone = service.delete_many([result["created"][0].id, 10 ** 9])
    assert gone["missing"] == [10 ** 9]''',
    "export": '''


def test_export():
    _new(@n@)
    text = service.export_csv()
    assert text.splitlines()[0].startswith("id,")
    assert all(name not in text.splitlines()[0] for name in PRIVATE_FIELDS)
    assert service.export_rows()''',
    "completeness": '''


def test_completeness():
    item = _new(@n@)
    assert service.missing_fields(item.id) == []
    assert service.completeness(item.id) == 100
    assert service.least_complete(5)''',
    "audit": '''


def test_audit_trail():
    item = service.create_logged(dict(SAMPLE, @sf@=_unique(@n@)))
    service.change_logged(item.id, {})
    assert [entry["action"] for entry in service.audit_trail(item.id)] == ["create", "change"]
    service.delete_logged(item.id)
    assert service.audit_trail(item.id)[-1]["action"] == "delete"''',
    "compare": '''


def test_differences_and_duplicate():
    item = _new(@n@)
    copy = service.duplicate(item.id, @sf@=_unique(@n2@))
    assert set(service.differences(item.id, copy.id)) == {"@sf@"}''',
    "permissions": '''


def test_permissions():
    item = _new(@n@)
    assert service.can_change({"role": "admin", "id": 1}, item)
    assert not service.can_change({"role": "viewer", "id": 1}, item)
    with pytest.raises(service.Forbidden):
        service.change_as({"role": "viewer", "id": 1}, item.id, {})''',
    "events": '''


def test_events():
    seen = []
    service.on("created", seen.append)
    item = service.create_and_notify(dict(SAMPLE, @sf@=_unique(@n@)))
    service.off("created", seen.append)
    assert [found.id for found in seen] == [item.id]''',
    "archive": '''


def test_archive_and_restore():
    item = _new(@n@)
    archive_id = service.archive(item.id)
    with pytest.raises(NotFound):
        service.details(item.id)
    assert any(row["id"] == archive_id for row in service.archived())
    assert service.restore(archive_id).id != item.id''',
    "history": '''


def test_history_and_revert():
    item = _new(@n@)
    service.change_tracked(item.id, {})
    assert len(service.versions(item.id)) == 1
    assert service.revert(item.id).id == item.id
    with pytest.raises(NotFound):
        service.revert(item.id, 99)''',
    "duplicates": '''


def test_duplicates_and_merge():
    keep, drop = _new(@n@), _new(@n2@)
    assert isinstance(service.find_duplicates(), dict)
    assert service.merge(keep.id, drop.id).id == keep.id
    with pytest.raises(NotFound):
        service.details(drop.id)''',
}

FEATURE_NEEDS = {"archive": ("details",), "history": ("details",), "duplicates": ("details",),
                 "compare": (), "audit": ()}


# Input: kind (str)
# Output: list[str]
# Processing: Which per-field features a field of this kind grows.
# Changed by: Claude
# Date: 2026-12-21
def field_features(kind: str) -> list[str]:
    out = ["check", "set", "many"]
    if kind not in SENSITIVE:
        out.append("get")
    if kind not in ("title", "name", "tags"):
        out.append("clear")
    if kind in NUMERIC:
        out += ["numeric", "rank"]
    if kind in SEARCHABLE:
        out.append("search")
    if kind not in NUMERIC and kind not in SENSITIVE and kind not in ("text", "tags"):
        out.append("freq")
    if kind == "tags":
        out.append("tags")
    if kind == "status":
        out.append("status")
    return out


# Input: kind (str)
# Output: list[str]
# Processing: Which repository finders a field of this kind grows.
# Changed by: Claude
# Date: 2026-12-21
def repo_features(kind: str) -> list[str]:
    if kind in SENSITIVE:
        return []
    if kind == "tags":
        return ["contains"]
    out = ["find", "count", "order"]
    if kind not in NUMERIC and kind != "text":
        out.append("distinct")
    return out


# Input: sf_kind (str), sample (object), entity (str)
# Output: str
# Processing: Python expression for a search-field value unique to test number n.
# Changed by: Claude
# Date: 2026-12-21
def _py_unique(sf_kind: str, sf: str, entity: str) -> str:
    if sf_kind == "email":
        return f'f"user{{n}}.{entity}@example.com"'
    if sf_kind in NUMERIC:
        return "1000 + n"
    return f'SAMPLE["{sf}"] + f" {{n}}"'


# Input: entity, ents, fields, search_field, level (float)
# Output: tuple[dict, list[str], callable]
# Processing: The plan for one entity, its entity features with what they need, and a test-number counter.
# Changed by: Claude
# Date: 2026-12-21
def _start(entity: str, ents: str, fields: list[tuple[str, str]], search_field: str, level: float):
    p = plan(entity, ents, fields, search_field, level)
    features = list(p["features"])
    for feature in list(features):
        for need in FEATURE_NEEDS.get(feature, ()):
            if need not in features:
                features.insert(0, need)
    counter = [100]

    # Input: none
    # Output: int
    # Processing: The next test number, so every test in a file gets its own unique record.
    # Changed by: Claude
    # Date: 2026-12-21
    def number() -> int:
        counter[0] += 1
        return counter[0]

    return p, list(dict.fromkeys(features)), number


# Input: kind (str), entity (str)
# Output: object
# Processing: The second value tests set a field to (a duration as text, as clients send it).
# Changed by: Claude
# Date: 2026-12-21
def _test_value(kind: str, entity: str):
    return "2h" if kind == "duration" else _other_value(kind, entity)


# Input: entity, ents, fields, search_field, level, files (dict[str, str]), pkg (str)
# Output: dict[str, str]
# Processing: Grow one Python entity's model, repository, service, routes and tests by its maturity.
# Changed by: Claude
# Date: 2026-12-21
def grow_python(entity: str, ents: str, fields: list[tuple[str, str]], search_field: str, level: float,
                files: dict[str, str], pkg: str) -> dict[str, str]:
    p, features, n = _start(entity, ents, fields, search_field, level)
    v, kinds = p["values"], p["kinds"]
    test_path = list(files)[4]
    domain = test_path.split("/")[1]
    model, repo, service, routes, test = (files[k] for k in files)
    checks = []
    for f, k in p["fields"]:
        rule, limit = _rule(k)
        checks.append(fill(PY_MODEL_CHECK, {**_with_field(v, f), "rule": fill(PY_RULES[rule], {"limit": limit})}))
    if checks:
        checks.append(PY_MODEL_PROBLEMS)
    model = model.replace("\n\nFIELDS = ", fill(PY_MODEL, v) + "".join(checks) + "\n\nFIELDS = ", 1) + fill(PY_MODEL_TAIL, v)
    repo_add, svc_add, route_add, table, test_add = [], [], [], [], []
    for f, k in p["fields"]:
        fv = {**_with_field(v, f), "query": QUERY_FOR_KIND.get(k, "")}
        for r in repo_features(k):
            if not (r == "find" and f == search_field):
                repo_add.append(fill(PY_REPO_FIELD[r], fv))
        other = _test_value(k, entity)
        for s in field_features(k):
            if s in ("set", "many", "clear") and f == search_field:
                continue
            if s != "check":
                svc_add.append(fill(PY_SERVICE_FIELD[s], fv))
            assert_set = (f"assert updated.{f} == {other!r}" if k in KEEPS_VALUE else f"assert updated.{f} is not None")
            test_add.append(fill(PY_TEST_FIELD[s], {**fv, "n": n(), "n2": n(), "value": repr(other),
                                                    "assert_set": assert_set}))
            if s in PY_ROUTE_FIELD:
                code, entries = PY_ROUTE_FIELD[s]
                route_add.append(fill(code, fv))
                table.append(fill(entries, fv))
                test_add += api_tests(s, fill(entries, fv), fv, "python", False, n, other)
    bad = _bad_value(fields)
    for feature in features:
        if feature in PY_REPO_FEATURE:
            repo_add.append(fill(PY_REPO_FEATURE[feature], v))
        svc_add.append(fill(PY_SERVICE_FEATURE[feature], v))
        extra = {"n": n(), "n2": n()}
        if feature == "check":
            extra["check_bad"] = (f"assert {bad[0]!r} in service.check(dict(SAMPLE, {bad[0]}={bad[1]!r}))" if bad
                                  else "assert isinstance(service.check({}), dict)")
        if feature == "bulk":
            extra["bulk_bad"] = (f"dict(SAMPLE, {bad[0]}={bad[1]!r})" if bad
                                 else f"dict(SAMPLE, {search_field}=_unique({extra['n2']}))")
            extra["bulk_errors"] = 1 if bad else 0
        made = fill(PY_TEST_FEATURE[feature], {**v, **extra})
        if feature == "bulk" and not bad:
            made = made.replace('len(result["created"]) == 1', 'len(result["created"]) == 2')
        test_add.append(made)
        if feature in PY_ROUTE_FEATURE:
            code, entries = PY_ROUTE_FEATURE[feature]
            route_add.append(fill(code, v))
            table.append(fill(entries, v))
            test_add += api_tests(feature, fill(entries, v), v, "python", False, n, None)
    if repo_add:
        repo = repo + "".join(repo_add) + "\n"
    if svc_add:
        service = service.replace("from " + pkg + ".errors import Conflict",
                                  "from " + pkg + ".errors import AppError, Conflict, NotFound, ValidationError", 1)
        service = service.replace("import FIELDS, " + v["E"], "import FIELDS, PRIVATE_FIELDS, " + v["E"], 1)
        service = service.replace('"""\n\nfrom ', '"""\n\nimport csv\nimport io\nimport re\n\nfrom ', 1)
        service = service.rstrip("\n") + "".join(svc_add) + "\n"
    if route_add:
        routes = routes.replace(f"from {pkg}.pagination import page_links",
                                f"from {pkg}.pagination import page_links\nfrom {pkg}.utils.web import parse_query", 1)
        routes = (routes + "".join(route_add).lstrip("\n").join(["\n", "\n"]) +
                  "\n\nROUTES += [\n    " + ",\n    ".join(table) + ",\n]\n")
    if test_add:
        head = fill(PY_TEST_HEAD, {**v, "unique": _py_unique(kinds[search_field], search_field, entity)})
        test = test.replace("from " + pkg + ".errors import Conflict, ValidationError",
                            "from " + pkg + ".errors import Conflict, NotFound, ValidationError", 1)
        test = test.replace('"""\n\nimport pytest', '"""\n\nimport csv\nimport io\n\nimport pytest', 1)
        test = test.replace("\nSAMPLE = ", f"\nfrom {pkg}.{domain}.models.{entity} import FIELDS, PRIVATE_FIELDS, {v['E']}\n"
                            f"from {pkg}.{domain}.routes import {entity}_routes as routes\n\nSAMPLE = ", 1)
        test = test.rstrip("\n") + head + "".join(test_add) + "\n"
    return dict(zip(files, (model, repo, service, routes, test)))


# ============================================================================ JavaScript / TypeScript

JS_MODEL = '''
export const PRIVATE_FIELDS = @private@;
export const REQUIRED_FIELDS = @required@;

/**
 * A short label for logs and admin lists.
 * @param item the @w@.
 * @returns the label.
 */
export function describe@E@(item@:any@) {
  return `@E@ #${item.id}: ${item.@sf@}`;
}

/**
 * The record as it may be shown: private fields (passwords, card numbers) left out.
 * @param item the @w@.
 * @returns a copy without private fields.
 */
export function public@E@(item@:any@) {
  return Object.fromEntries(Object.entries(item).filter(([k]) => !PRIVATE_FIELDS.includes(k)));
}

/**
 * The fields that have no value yet, in declaration order.
 * @param item the @w@.
 * @returns field names; empty when the record is complete.
 */
export function missing@E@Fields(item@:any@) {
  return FIELDS.filter(name => item[name] == null || item[name] === '' || (Array.isArray(item[name]) && !item[name].length));
}

/**
 * The fields whose values differ between two records.
 * @param a one @w@.
 * @param b another @w@.
 * @returns field name to [a's value, b's value].
 */
export function @ce@Differences(a@:any@, b@:any@) {
  const out@:Record<string, any>@ = {};
  for (const name of FIELDS) {
    if (JSON.stringify(a[name]) !== JSON.stringify(b[name])) out[name] = [a[name], b[name]];
  }
  return out;
}
'''

JS_REPO_FIELD = {
    "find": '''
/**
 * Every @w@ whose @fw@ equals the value.
 * @param value the @fw@ to look for.
 * @returns matching records, possibly none.
 */
export function findBy@F@(value@:any@) {
  return find({ @f@: value });
}
''',
    "count": '''
/**
 * How many @ws@ have exactly this @fw@.
 * @param value the @fw@ to count.
 * @returns the number of matching rows.
 */
export function countBy@F@(value@:any@) {
  return table(TABLE).where({ @f@: value }).length;
}
''',
    "order": '''
/**
 * All @ws@ sorted by @fw@; rows without one come last.
 * @param descending largest first when true.
 * @param limit keep only this many, or all of them when undefined.
 * @returns the sorted records.
 */
export function orderBy@F@(descending = false, limit@:number | undefined@ = undefined) {
  const rows = table(TABLE).all();
  const present = rows.filter((row@:any@) => row.@f@ != null);
  present.sort((a@:any@, b@:any@) => (a.@f@ < b.@f@ ? -1 : a.@f@ > b.@f@ ? 1 : 0) * (descending ? -1 : 1));
  const chosen = [...present, ...rows.filter((row@:any@) => row.@f@ == null)];
  return (limit === undefined ? chosen : chosen.slice(0, limit)).map(make@E@);
}
''',
    "distinct": '''
/**
 * Each @fw@ in use, once, in the order it was first stored.
 * @returns the values; empty values are left out.
 */
export function distinct@F@Values() {
  const seen@:any[]@ = [];
  for (const row of table(TABLE).all()) {
    const value = row.@f@;
    if (value != null && value !== '' && !seen.includes(value)) seen.push(value);
  }
  return seen;
}
''',
    "contains": '''
/**
 * The @ws@ whose @fw@ list includes the value.
 * @param value one entry of the list.
 * @returns matching records.
 */
export function with@F@Containing(value@:any@) {
  return table(TABLE).all().filter((row@:any@) => (row.@f@ || []).includes(value)).map(make@E@);
}
''',
}

JS_REPO_FEATURE = {
    "details": '''
/** How many @ws@ are stored. */
export function count() {
  return table(TABLE).all().length;
}

/**
 * Whether a @w@ with this id is stored.
 * @param id the id to look up.
 * @returns true or false; never throws NotFound.
 */
export function exists(id@:number@) {
  return table(TABLE).all().some((row@:any@) => row.id === id);
}

/**
 * The @ws@ with these ids, in the order given, skipping ids that are not stored.
 * @param ids the ids.
 * @returns the records found.
 */
export function getMany(ids@:number[]@) {
  const rows = new Map(table(TABLE).all().map((row@:any@) => [row.id, row]));
  return ids.filter(id => rows.has(id)).map(id => make@E@(rows.get(id)));
}

/**
 * A slice of the @ws@ in storage order, for cursor-style paging.
 * @param offset how many rows to skip.
 * @param limit how many rows to return at most.
 * @returns the records in the window.
 */
export function rowsWindow(offset = 0, limit = 20) {
  return table(TABLE).all().sort((a@:any@, b@:any@) => a.id - b.id).slice(offset, offset + limit).map(make@E@);
}
''',
    "bulk": '''
/**
 * Store several @ws@ at once.
 * @param items records that are already valid.
 * @returns the stored records, with their ids.
 */
export function addMany(items@:any[]@) {
  return items.map(item => add(item));
}

/**
 * Apply the same changes to every @w@ matching the conditions.
 * @param changes field name to new value.
 * @param conditions field name to the value it must have.
 * @returns how many rows changed.
 */
export function updateWhere(changes@:Record<string, any>@, conditions@:Record<string, any>@) {
  const rows = table(TABLE).where(conditions);
  for (const row of rows) table(TABLE).update(row.id, changes);
  return rows.length;
}

/**
 * Delete every @w@ matching the conditions.
 * @param conditions field name to the value it must have.
 * @returns how many rows were deleted.
 */
export function removeWhere(conditions@:Record<string, any>@) {
  const rows = table(TABLE).where(conditions);
  for (const row of rows) table(TABLE).delete(row.id);
  return rows.length;
}
''',
    "archive": '''
const ARCHIVE = `${TABLE}_archive`;

/**
 * Move a @w@ out of the live table into the archive.
 * @param id the @w@ to archive.
 * @returns the id of the archived copy.
 * @throws NotFound when there is no such @w@.
 */
export function moveToArchive(id@:number@) {
  const row = table(TABLE).get(id);
  table(TABLE).delete(id);
  return table(ARCHIVE).insert({ ...row, originalId: row.id }).id;
}

/** Every archived @w@, as stored (with its original id). */
export function archivedRows() {
  return table(ARCHIVE).all();
}

/**
 * Put an archived @w@ back in the live table. It gets a new id.
 * @param archiveId the id returned by moveToArchive.
 * @returns the restored record.
 */
export function restoreFromArchive(archiveId@:number@) {
  const row = table(ARCHIVE).get(archiveId);
  table(ARCHIVE).delete(archiveId);
  const { id, originalId, ...data } = row;
  return add(make@E@(data));
}
''',
    "history": '''
const HISTORY = `${TABLE}_history`;

/**
 * Keep a copy of a @w@ as it was before a change.
 * @param id which @w@.
 * @param row its fields before the change.
 */
export function saveVersion(id@:number@, row@:Record<string, any>@) {
  table(HISTORY).insert({ @ce@Id: id, row: { ...row } });
}

/**
 * Earlier versions of a @w@, oldest first.
 * @param id which @w@.
 * @returns the earlier field sets.
 */
export function versions(id@:number@) {
  return table(HISTORY).where({ @ce@Id: id }).map((entry@:any@) => entry.row);
}
''',
}

JS_SERVICE_FIELD = {
    "set": '''
/**
 * Change only the @fw@ of one @w@.
 * The value goes through the same cleaning and validation as a full update.
 * @param id which @w@.
 * @param value the new @fw@.
 * @returns the updated record.
 * @throws ValidationError when the new value breaks a rule; NotFound when there is no such @w@.
 */
export function set@F@(id@:number@, value@:any@) {
  return change(id, { @f@: value });
}
''',
    "clear": '''
/**
 * Remove the @fw@ of one @w@ (it is optional).
 * @param id which @w@.
 * @returns the updated record.
 */
export function clear@F@(id@:number@) {
  return change(id, { @f@: null });
}
''',
    "numeric": '''
/**
 * Count, smallest, largest, total and mean @fw@ over all @ws@.
 * @returns the summary; every value but the count is null when no @w@ has a @fw@.
 */
export function @cf@Summary() {
  const values = repository.all@Ents@().map((item@:any@) => item.@f@).filter((v@:any@) => v != null);
  if (!values.length) return { count: 0, min: null, max: null, total: null, mean: null };
  const total = values.reduce((sum@:number@, v@:number@) => sum + v, 0);
  return { count: values.length, min: Math.min(...values), max: Math.max(...values), total, mean: total / values.length };
}

/**
 * The @ws@ whose @fw@ lies between two bounds, both included.
 * @param low the smallest @fw@ to keep, or null for no lower bound.
 * @param high the largest @fw@ to keep, or null for no upper bound.
 * @returns the matching records.
 */
export function with@F@Between(low@:number | null@ = null, high@:number | null@ = null) {
  const found@:any[]@ = [];
  for (const item of repository.all@Ents@()) {
    const value = item.@f@;
    if (value == null) continue;
    if (low != null && value < low) continue;
    if (high != null && value > high) continue;
    found.push(item);
  }
  return found;
}
''',
    "search": '''
/**
 * The @ws@ whose @fw@ contains the query, ignoring case.
 * @param query the text to look for.
 * @param limit the most results to return.
 * @returns the matches, shortest first.
 */
export function search@F@(query@:string@, limit = 20) {
  const needle = String(query || '').trim().toLowerCase();
  if (!needle) return [];
  const found = repository.all@Ents@().filter((item@:any@) => String(item.@f@ ?? '').toLowerCase().includes(needle));
  found.sort((a@:any@, b@:any@) => String(a.@f@ ?? '').length - String(b.@f@ ?? '').length);
  return found.slice(0, limit);
}
''',
    "tags": '''
/**
 * Add one entry to a @w@'s @fw@ (no duplicates).
 * @param id which @w@.
 * @param value the entry.
 * @returns the updated record.
 */
export function add@F@Entry(id@:number@, value@:any@) {
  const current = [...(repository.get(id).@f@ || [])];
  if (!current.includes(value)) current.push(value);
  return change(id, { @f@: current });
}

/**
 * Remove one entry from a @w@'s @fw@, if it is there.
 * @param id which @w@.
 * @param value the entry.
 * @returns the updated record.
 */
export function remove@F@Entry(id@:number@, value@:any@) {
  return change(id, { @f@: (repository.get(id).@f@ || []).filter((entry@:any@) => entry !== value) });
}

/**
 * How many @ws@ carry each @fw@ entry, most used first.
 * @returns [entry, count] pairs.
 */
export function @cf@Counts() {
  const counts = new Map();
  for (const item of repository.all@Ents@()) {
    for (const entry of item.@f@ || []) counts.set(entry, (counts.get(entry) || 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
}
''',
    "status": '''
/** Which @fw@ a @w@ may move to from each @fw@. */
export const ALLOWED_@F@@:Record<string, string[]>@ = { open: ['done', 'cancelled'], done: [], cancelled: ['open'] };

/**
 * Move a @w@ to a new @fw@, if the move is allowed.
 * @param id which @w@.
 * @param next the @fw@ to move to.
 * @returns the updated record.
 * @throws ValidationError when the move is not allowed from the current @fw@.
 */
export function transition@F@(id@:number@, next@:string@) {
  const current = repository.get(id).@f@;
  if (current != null && !(ALLOWED_@F@[current] || []).includes(next)) {
    throw new ValidationError('cannot change @fw@', { @f@: `${current} -> ${next} is not allowed` });
  }
  return change(id, { @f@: next });
}
''',
}

JS_SERVICE_FEATURE = {
    "details": '''
/**
 * One @w@ by id.
 * @param id which @w@.
 * @throws NotFound when there is no such @w@.
 */
export function details(id@:number@) {
  return repository.get(id);
}
''',
    "check": '''
/**
 * What is wrong with a @w@ payload, without storing anything.
 * @param input the payload a client would send.
 * @returns field name to problem; empty when the payload is valid.
 */
export function check(input@:Record<string, any>@) {
  try {
    validate@E@(prepare(input));
  } catch (error) {
    if (error instanceof ValidationError) return { ...error.details };
    throw error;
  }
  return {};
}
''',
    "report": '''
/**
 * An overview of all @ws@: how many, and how often each field is filled in.
 * @returns total and filled (field name to count).
 */
export function report() {
  const items = repository.all@Ents@();
  const filled@:Record<string, number>@ = {};
  for (const name of FIELDS) {
    filled[name] = items.filter((item@:any@) => item[name] != null && item[name] !== '' && !(Array.isArray(item[name]) && !item[name].length)).length;
  }
  return { total: items.length, filled };
}
''',
    "bulk": '''
/**
 * Create several @ws@, keeping going past the ones that fail.
 * @param rows payloads, as create() takes them.
 * @returns the created records and, for each failure, its index and error.
 */
export function createMany(rows@:Record<string, any>[]@) {
  const created@:any[]@ = [];
  const errors@:any[]@ = [];
  rows.forEach((row, index) => {
    try {
      created.push(create(row));
    } catch (error) {
      if (!(error instanceof AppError)) throw error;
      errors.push({ index, error: error.toJSON() });
    }
  });
  return { created, errors };
}

/**
 * Delete several @ws@; ids that are not stored are reported, not thrown.
 * @param ids the ids to delete.
 * @returns the deleted and missing ids.
 */
export function deleteMany(ids@:number[]@) {
  const deleted@:number[]@ = [];
  const missing@:number[]@ = [];
  for (const id of ids) {
    try {
      remove(id);
      deleted.push(id);
    } catch (error) {
      if (!(error instanceof NotFound)) throw error;
      missing.push(id);
    }
  }
  return { deleted, missing };
}
''',
    "export": '''
/** Every @w@ as a plain object without private fields, for exports and backups. */
export function exportRows() {
  return repository.all@Ents@().map(public@E@);
}

/**
 * Every @w@ as CSV text with a header row; private fields are left out.
 * @returns the CSV text.
 */
export function exportCsv() {
  const columns = ['id', ...FIELDS.filter(name => !PRIVATE_FIELDS.includes(name))];
  const cell = (value@:any@) => {
    const text = Array.isArray(value) ? value.join(';') : value == null ? '' : String(value);
    return /[",\\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const lines = [columns.join(',')];
  const rows@:any[]@ = exportRows();
  for (const row of rows) lines.push(columns.map(name => cell(row[name])).join(','));
  return lines.join('\\n') + '\\n';
}
''',
    "completeness": '''
/**
 * The fields one @w@ still lacks.
 * @param id which @w@.
 */
export function missingFields(id@:number@) {
  return missing@E@Fields(repository.get(id));
}

/**
 * How complete one @w@ is, as a whole percentage of its fields filled in.
 * @param id which @w@.
 */
export function completeness(id@:number@) {
  return Math.round((100 * (FIELDS.length - missingFields(id).length)) / FIELDS.length);
}

/**
 * The @ws@ with the most missing fields first, for a clean-up list.
 * @param limit how many to return.
 * @returns [id, completeness] pairs.
 */
export function leastComplete(limit = 10) {
  return repository.all@Ents@()
    .map((item@:any@) => [item.id, completeness(item.id)])
    .sort((a@:any@, b@:any@) => a[1] - b[1] || a[0] - b[0])
    .slice(0, limit);
}
''',
    "audit": '''
/** Every logged change, oldest first. */
export const AUDIT@:any[]@ = [];

/**
 * Write one entry to the audit log.
 * @param action what happened.
 * @param id which @w@.
 * @param details anything worth keeping.
 */
export function recordEvent(action@:string@, id@:number@, details@:Record<string, any>@ = {}) {
  AUDIT.push({ action, id, details });
}

/**
 * The audit entries for one @w@, or all of them.
 * @param id which @w@, or undefined for every entry.
 * @returns the entries, oldest first.
 */
export function auditTrail(id@:number | undefined@ = undefined) {
  return AUDIT.filter(entry => id === undefined || entry.id === id);
}

/** create(), and record it in the audit log. */
export function createLogged(input@:Record<string, any>@) {
  const item = create(input);
  recordEvent('create', item.id);
  return item;
}

/** change(), and record which fields it touched in the audit log. */
export function changeLogged(id@:number@, input@:Record<string, any>@) {
  const item = change(id, input);
  recordEvent('change', id, { fields: Object.keys(input).sort() });
  return item;
}

/** remove(), and record it in the audit log. */
export function removeLogged(id@:number@) {
  remove(id);
  recordEvent('delete', id);
}
''',
    "compare": '''
/**
 * The fields whose values differ between two @ws@.
 * @returns field name to [first value, second value].
 */
export function differences(firstId@:number@, secondId@:number@) {
  return @ce@Differences(repository.get(firstId), repository.get(secondId));
}

/**
 * Store a copy of a @w@ with some fields changed (the @sfw@ must differ).
 * @param id the @w@ to copy.
 * @param changes the fields to change.
 * @returns the new record.
 * @throws Conflict when the copy's @sfw@ is already taken.
 */
export function duplicate(id@:number@, changes@:Record<string, any>@) {
  const { id: _old, ...data } = repository.get(id);
  return create({ ...data, ...changes });
}
''',
    "permissions": '''
/** The user may not do this to a @w@. */
export class Forbidden extends AppError {
  status = 403;
}

/** Roles that may change any @w@. */
export const EDIT_ROLES = ['admin', 'editor'];

/** Whether a user may see a @w@: everyone signed in may. */
export function canView(user@:any@, item@:any@) {
  return Boolean(user) && item != null;
}

/**
 * Whether a user may change a @w@: editors and admins, or its owner.
 * @param user an object with role and id.
 * @param item the @w@.
 */
export function canChange(user@:any@, item@:any@) {
  if (!user) return false;
  return EDIT_ROLES.includes(user.role) || (item && item.ownerId === user.id);
}

/**
 * change(), but only for a user allowed to make it.
 * @throws Forbidden when canChange() says no.
 */
export function changeAs(user@:any@, id@:number@, input@:Record<string, any>@) {
  if (!canChange(user, repository.get(id))) throw new Forbidden('not allowed to change this @w@', { role: user && user.role });
  return change(id, input);
}
''',
    "events": '''
/** Event name to the functions called when it happens. */
const LISTENERS = new Map();

/** Call listener(payload) every time the event happens. */
export function on(event@:string@, listener@:(payload: any) => void@) {
  if (!LISTENERS.has(event)) LISTENERS.set(event, []);
  LISTENERS.get(event).push(listener);
}

/** Stop calling a listener; unknown listeners are ignored. */
export function off(event@:string@, listener@:(payload: any) => void@) {
  const list = LISTENERS.get(event) || [];
  const at = list.indexOf(listener);
  if (at >= 0) list.splice(at, 1);
}

/**
 * Call every listener of an event, in the order they were added.
 * @returns how many listeners were called.
 */
export function emit(event@:string@, payload@:any@) {
  const list = [...(LISTENERS.get(event) || [])];
  for (const listener of list) listener(payload);
  return list.length;
}

/** create(), then tell the "created" listeners. */
export function createAndNotify(input@:Record<string, any>@) {
  const item = create(input);
  emit('created', item);
  return item;
}
''',
    "archive": '''
/**
 * Take a @w@ out of listings but keep it, so it can be restored.
 * @returns the archive id.
 */
export function archive(id@:number@) {
  return repository.moveToArchive(id);
}

/** Every archived @w@. */
export function archived() {
  return repository.archivedRows();
}

/**
 * Bring an archived @w@ back. It gets a new id.
 * @throws Conflict when another @w@ took its @sfw@ in the meantime.
 */
export function restore(archiveId@:number@) {
  const row = repository.archivedRows().find((r@:any@) => r.id === archiveId);
  if (row && repository.findBy@Sf@(row.@sf@).length) throw new Conflict('@w@ already exists', { @sf@: row.@sf@ });
  return repository.restoreFromArchive(archiveId);
}
''',
    "history": '''
/** change(), keeping the earlier version so it can be looked at or brought back. */
export function changeTracked(id@:number@, input@:Record<string, any>@) {
  repository.saveVersion(id, repository.get(id));
  return change(id, input);
}

/** Earlier versions of a @w@, oldest first. */
export function versions(id@:number@) {
  return repository.versions(id);
}

/**
 * Bring back an earlier version of a @w@ (by default the last one).
 * @throws NotFound when there is no such version.
 */
export function revert(id@:number@, index = -1) {
  const earlier = repository.versions(id);
  const at = index < 0 ? earlier.length + index : index;
  if (at < 0 || at >= earlier.length) throw new NotFound('no such version', { index });
  const { id: _old, ...data } = earlier[at];
  return changeTracked(id, data);
}
''',
    "duplicates": '''
/**
 * Records whose @sfw@ is the same once case and spaces are ignored.
 * @returns normalised @sfw@ to the ids sharing it (only groups of two or more).
 */
export function findDuplicates() {
  const groups@:Record<string, number[]>@ = {};
  for (const item of repository.all@Ents@()) {
    const key = String(item.@sf@ ?? '').toLowerCase().split(/\\s+/).filter(Boolean).join(' ');
    (groups[key] ||= []).push(item.id);
  }
  return Object.fromEntries(Object.entries(groups).filter(([, ids]) => ids.length > 1));
}

/**
 * Fold one @w@ into another: fill the kept one's empty fields, then delete the other.
 * @returns the kept record.
 */
export function merge(keepId@:number@, dropId@:number@) {
  const kept = repository.get(keepId);
  const dropped = repository.get(dropId);
  const fills@:Record<string, any>@ = {};
  for (const name of missing@E@Fields(kept)) {
    if (!missing@E@Fields(dropped).includes(name)) fills[name] = dropped[name];
  }
  remove(dropId);
  return Object.keys(fills).length ? change(keepId, fills) : kept;
}
''',
}

JS_ROUTE_FIELD = {
    "set": ('''
/** PUT @base@/<id>/@f@ with body {"value": ...}: change one field. */
export function set@E@@F@(request@:Record<string, any>@, id@:number@) {
  const value = (request.body || {}).value;
  return handle(() => [200, toApi(service.set@F@(id, value))]);
}
''', "['PUT', `${BASE}/<id>/@f@`, set@E@@F@]"),
    "numeric": ('''
/** GET @base@/stats/@f@: count, smallest, largest, total and mean @fw@. */
export function @ce@@F@Summary(request@:Record<string, any>@) {
  return [200, service.@cf@Summary()];
}

/** GET @base@/range/@f@?low=..&high=..: the @ws@ with a @fw@ in that range. */
export function @ce@@F@Range(request@:Record<string, any>@) {
  const params = parseQuery(request.query || '');
  const low = params.low != null && params.low !== '' ? Number(params.low) : null;
  const high = params.high != null && params.high !== '' ? Number(params.high) : null;
  return [200, { items: service.with@F@Between(low, high).map(toApi) }];
}
''', "['GET', `${BASE}/stats/@f@`, @ce@@F@Summary],\n  ['GET', `${BASE}/range/@f@`, @ce@@F@Range]"),
    "search": ('''
/** GET @base@/search/@f@?q=..: the @ws@ whose @fw@ contains q. */
export function search@E@@F@(request@:Record<string, any>@) {
  const params = parseQuery(request.query || '');
  return [200, { items: service.search@F@(params.q || '', Number(params.limit || 20)).map(toApi) }];
}
''', "['GET', `${BASE}/search/@f@`, search@E@@F@]"),
    "tags": ('''
/** GET @base@/counts/@f@: how often each @fw@ entry is used. */
export function @ce@@F@Counts(request@:Record<string, any>@) {
  return [200, { counts: service.@cf@Counts().map(([value, count]) => ({ value, count })) }];
}
''', "['GET', `${BASE}/counts/@f@`, @ce@@F@Counts]"),
    "status": ('''
/** POST @base@/<id>/@f@ with body {"to": ...}: move to another @fw@. */
export function transition@E@@F@(request@:Record<string, any>@, id@:number@) {
  const target = (request.body || {}).to;
  return handle(() => [200, toApi(service.transition@F@(id, target))]);
}
''', "['POST', `${BASE}/<id>/@f@`, transition@E@@F@]"),
}

JS_ROUTE_FEATURE = {
    "details": ('''
/** GET @base@/<id>: one @w@. */
export function get@E@(request@:Record<string, any>@, id@:number@) {
  return handle(() => [200, toApi(service.details(id))]);
}
''', "['GET', `${BASE}/<id>`, get@E@]"),
    "check": ('''
/** POST @base@/check: what is wrong with a payload, without storing it. */
export function check@E@(request@:Record<string, any>@) {
  const problems = service.check(fromApi(request.body || {}, FIELDS));
  return [Object.keys(problems).length ? 422 : 200, { problems }];
}
''', "['POST', `${BASE}/check`, check@E@]"),
    "report": ('''
/** GET @base@/report: totals and how often each field is filled in. */
export function @ce@Report(request@:Record<string, any>@) {
  return [200, service.report()];
}
''', "['GET', `${BASE}/report`, @ce@Report]"),
    "bulk": ('''
/** POST @base@/bulk with body {"items": [...]}: create several, reporting failures. */
export function create@Ents@InBulk(request@:Record<string, any>@) {
  const rows = ((request.body || {}).items || []).map((row@:any@) => fromApi(row, FIELDS));
  const result = service.createMany(rows);
  return [result.errors.length ? 207 : 201, { created: result.created.map(toApi), errors: result.errors }];
}
''', "['POST', `${BASE}/bulk`, create@Ents@InBulk]"),
    "export": ('''
/** GET @base@/export: every @w@ as CSV. */
export function export@Ents@(request@:Record<string, any>@) {
  return [200, { csv: service.exportCsv() }];
}
''', "['GET', `${BASE}/export`, export@Ents@]"),
    "completeness": ('''
/** GET @base@/<id>/completeness: how complete one @w@ is and what it lacks. */
export function @ce@Completeness(request@:Record<string, any>@, id@:number@) {
  return handle(() => [200, { percent: service.completeness(id), missing: service.missingFields(id) }]);
}
''', "['GET', `${BASE}/<id>/completeness`, @ce@Completeness]"),
    "audit": ('''
/** GET @base@/<id>/audit: the audit entries of one @w@. */
export function @ce@Audit(request@:Record<string, any>@, id@:number@) {
  return [200, { entries: service.auditTrail(id) }];
}
''', "['GET', `${BASE}/<id>/audit`, @ce@Audit]"),
    "archive": ('''
/** POST @base@/<id>/archive: archive one @w@. */
export function archive@E@(request@:Record<string, any>@, id@:number@) {
  return handle(() => [200, { archiveId: service.archive(id) }]);
}
''', "['POST', `${BASE}/<id>/archive`, archive@E@]"),
    "history": ('''
/** GET @base@/<id>/versions: earlier versions of one @w@. */
export function @ce@Versions(request@:Record<string, any>@, id@:number@) {
  return [200, { versions: service.versions(id).map(toApi) }];
}
''', "['GET', `${BASE}/<id>/versions`, @ce@Versions]"),
    "duplicates": ('''
/** GET @base@/duplicates: groups of @ws@ that look like the same one. */
export function @ce@Duplicates(request@:Record<string, any>@) {
  return [200, { groups: service.findDuplicates() }];
}
''', "['GET', `${BASE}/duplicates`, @ce@Duplicates]"),
}

JS_TEST_HEAD = '''
/** A @sfw@ no other test in this file uses. */
function unique(n@:number@)@:any@ {
  return @unique@;
}

/** Create a @w@ with its own @sfw@. */
function fresh(n@:number@, changes@:Record<string, any>@ = {})@:any@ {
  return service.create({ ...SAMPLE, ...changes, @sf@: unique(n) });
}
'''

JS_TEST_FIELD = {
    "set": '''
test('set @fw@', () => {
  const item = fresh(@n@);
  const updated = service.set@F@(item.id, @value@);
  @assert_set@
});
''',
    "clear": '''
test('clear @fw@', () => {
  const item = fresh(@n@);
  assert.equal(service.clear@F@(item.id).@f@, null);
});
''',
    "numeric": '''
test('@fw@ summary and range', () => {
  fresh(@n@);
  const summary = service.@cf@Summary();
  assert.ok(summary.count >= 1 && summary.min <= summary.mean && summary.mean <= summary.max);
  assert.ok(service.with@F@Between(summary.min, summary.max).length);
  assert.deepEqual(service.with@F@Between(summary.max + 1, null), []);
});
''',
    "search": '''
test('search @fw@', () => {
  const item = fresh(@n@);
  assert.ok(service.search@F@('@query@', 1000).some((found@:any@) => found.id === item.id));
  assert.deepEqual(service.search@F@(''), []);
});
''',
    "tags": '''
test('@fw@ entries', () => {
  const item = fresh(@n@);
  assert.ok(service.add@F@Entry(item.id, 'extra').@f@.includes('extra'));
  assert.ok(!service.remove@F@Entry(item.id, 'extra').@f@.includes('extra'));
  assert.ok(service.@cf@Counts().length);
});
''',
    "status": '''
test('transition @fw@', () => {
  const item = fresh(@n@, { @f@: 'open' });
  assert.equal(service.transition@F@(item.id, 'done').@f@, 'done');
  assert.throws(() => service.transition@F@(item.id, 'open'));
});
''',
}

JS_TEST_FEATURE = {
    "details": '''
test('details', () => {
  const item = fresh(@n@);
  assert.equal(service.details(item.id).id, item.id);
  assert.throws(() => service.details(10 ** 9));
});
''',
    "check": '''
test('check', () => {
  assert.deepEqual(service.check({ ...SAMPLE }), {});
  @check_bad@
});
''',
    "report": '''
test('report', () => {
  fresh(@n@);
  const summary = service.report();
  assert.ok(summary.total >= 1);
  assert.deepEqual(Object.keys(summary.filled).sort(), [...@names@].sort());
});
''',
    "bulk": '''
test('create and delete many', () => {
  const result = service.createMany([{ ...SAMPLE, @sf@: unique(@n@) }, @bulk_bad@]);
  assert.equal(result.created.length, @bulk_created@);
  assert.equal(result.errors.length, @bulk_errors@);
  assert.deepEqual(service.deleteMany([result.created[0].id, 10 ** 9]).missing, [10 ** 9]);
});
''',
    "export": '''
test('export', () => {
  fresh(@n@);
  const header = service.exportCsv().split('\\n')[0];
  assert.ok(header.startsWith('id,'));
  for (const name of @private@) assert.ok(!header.includes(name));
  assert.ok(service.exportRows().length);
});
''',
    "completeness": '''
test('completeness', () => {
  const item = fresh(@n@);
  assert.deepEqual(service.missingFields(item.id), []);
  assert.equal(service.completeness(item.id), 100);
  assert.ok(service.leastComplete(5).length);
});
''',
    "audit": '''
test('audit trail', () => {
  const item = service.createLogged({ ...SAMPLE, @sf@: unique(@n@) });
  service.changeLogged(item.id, {});
  assert.deepEqual(service.auditTrail(item.id).map((entry@:any@) => entry.action), ['create', 'change']);
  service.removeLogged(item.id);
  assert.equal(service.auditTrail(item.id).at(-1).action, 'delete');
});
''',
    "compare": '''
test('differences and duplicate', () => {
  const item = fresh(@n@);
  const copy = service.duplicate(item.id, { @sf@: unique(@n2@) });
  assert.deepEqual(Object.keys(service.differences(item.id, copy.id)), ['@sf@']);
});
''',
    "permissions": '''
test('permissions', () => {
  const item = fresh(@n@);
  assert.ok(service.canChange({ role: 'admin', id: 1 }, item));
  assert.ok(!service.canChange({ role: 'viewer', id: 1 }, item));
  assert.throws(() => service.changeAs({ role: 'viewer', id: 1 }, item.id, {}), service.Forbidden);
});
''',
    "events": '''
test('events', () => {
  const seen@:any[]@ = [];
  const listener = (item@:any@) => seen.push(item);
  service.on('created', listener);
  const item = service.createAndNotify({ ...SAMPLE, @sf@: unique(@n@) });
  service.off('created', listener);
  assert.deepEqual(seen.map(found => found.id), [item.id]);
});
''',
    "archive": '''
test('archive and restore', () => {
  const item = fresh(@n@);
  const archiveId = service.archive(item.id);
  assert.throws(() => service.details(item.id));
  assert.ok(service.archived().some((row@:any@) => row.id === archiveId));
  assert.notEqual(service.restore(archiveId).id, item.id);
});
''',
    "history": '''
test('history and revert', () => {
  const item = fresh(@n@);
  service.changeTracked(item.id, {});
  assert.equal(service.versions(item.id).length, 1);
  assert.equal(service.revert(item.id).id, item.id);
  assert.throws(() => service.revert(item.id, 99));
});
''',
    "duplicates": '''
test('duplicates and merge', () => {
  const keep = fresh(@n@);
  const drop = fresh(@n2@);
  assert.equal(typeof service.findDuplicates(), 'object');
  assert.equal(service.merge(keep.id, drop.id).id, keep.id);
  assert.throws(() => service.details(drop.id));
});
''',
}


# ============================================================================ more growth: checks, per-field extras,
# sorting, filter queries, CSV import, caching, and API tests for every route

PY_RULES = {
    "number": '''if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "must be a number"
        if value < 0:
            return "cannot be negative"''',
    "rating": '''if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "must be a number"
        if not 1 <= value <= 5:
            return "must be between 1 and 5"''',
    "duration": '''if isinstance(value, bool) or not isinstance(value, (int, str)):
            return "must be seconds or a duration like 1h30m"''',
    "status": '''if value not in ("open", "done", "cancelled"):
            return "is not a known status"''',
    "tags": '''if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
            return "must be a list of words"''',
    "text": '''if not isinstance(value, str):
            return "must be text"
        if len(value) > @limit@:
            return "is too long (at most @limit@ characters)"''',
}

JS_RULES = {
    "number": '''if (typeof value !== 'number' || Number.isNaN(value)) return 'must be a number';
  if (value < 0) return 'cannot be negative';''',
    "rating": '''if (typeof value !== 'number' || Number.isNaN(value)) return 'must be a number';
  if (value < 1 || value > 5) return 'must be between 1 and 5';''',
    "duration": '''if (typeof value !== 'number' && typeof value !== 'string') return 'must be seconds or a duration like 1h30m';''',
    "status": '''if (!['open', 'done', 'cancelled'].includes(value)) return 'is not a known status';''',
    "tags": '''if (!Array.isArray(value) || !value.every((entry@:any@) => typeof entry === 'string')) return 'must be a list of words';''',
    "text": '''if (typeof value !== 'string') return 'must be text';
  if (value.length > @limit@) return 'is too long (at most @limit@ characters)';''',
}

TEXT_LIMITS = {"title": 200, "name": 120, "text": 5000}


# Input: kind (str)
# Output: tuple[str, int]
# Processing: Which field rule a kind gets, and its length limit for text.
# Changed by: Claude
# Date: 2026-12-21
def _rule(kind: str) -> tuple[str, int]:
    if kind == "rating":
        return "rating", 0
    if kind == "duration":
        return "duration", 0
    if kind in NUMERIC:
        return "number", 0
    if kind in ("status", "tags"):
        return kind, 0
    return "text", TEXT_LIMITS.get(kind, 255)


PY_MODEL_CHECK = '''
    @staticmethod
    def check_@f@(value):
        """The problem with a @fw@ value, or None when it is acceptable.

        Args:
            value: a candidate @fw@ (None means "not given" and is accepted).

        Returns:
            A short message for the API, or None.
        """
        if value is None:
            return None
        @rule@
        return None
'''

PY_MODEL_PROBLEMS = '''
    def problems(self):
        """Every field-level problem, by field name (see the check_ methods).

        Returns:
            A dict of field name to message; empty when every field is acceptable.
        """
        found = {}
        for name in FIELDS:
            rule = getattr(type(self), "check_" + name, None)
            message = rule(getattr(self, name)) if rule else None
            if message:
                found[name] = message
        return found
'''

JS_MODEL_CHECK = '''
/**
 * The problem with a @fw@ value, or null when it is acceptable.
 * @param value a candidate @fw@ (null or undefined means "not given" and is accepted).
 * @returns a short message for the API, or null.
 */
export function check@E@@F@(value@:any@)@:string | null@ {
  if (value == null) return null;
  @rule@
  return null;
}
'''

JS_MODEL_PROBLEMS = '''
/** Field name to its check function, for the fields that have one. */
export const @E@_CHECKS@:Record<string, (value: any) => string | null>@ = { @checks@ };

/**
 * Every field-level problem, by field name (see the check functions).
 * @param item the @w@.
 * @returns field name to message; empty when every field is acceptable.
 */
export function @ce@Problems(item@:any@) {
  const found@:Record<string, string>@ = {};
  for (const [name, rule] of Object.entries(@E@_CHECKS)) {
    const message = rule(item[name]);
    if (message) found[name] = message;
  }
  return found;
}
'''

PY_SERVICE_FIELD.update({
    "get": '''

def get_@f@(@e@_id):
    """The @fw@ of one @w@.

    Raises:
        NotFound: when there is no such @w@.
    """
    return repository.get(@e@_id).@f@''',
    "many": '''

def set_@f@_for_many(ids, value):
    """Give several @ws@ the same @fw@.

    Args:
        ids: the @ws@ to change.
        value: the new @fw@.

    Returns:
        The updated @E@ records, in the order of ``ids``.
    """
    return [set_@f@(@e@_id, value) for @e@_id in ids]''',
    "freq": '''

def @f@_frequencies(limit=None):
    """How many @ws@ share each @fw@, most common first.

    Args:
        limit: keep only this many values, or all of them when None.

    Returns:
        A list of (value, count) pairs.
    """
    counts = {}
    for item in repository.all_@ents@():
        value = item.@f@
        if value in (None, ""):
            continue
        counts[value] = counts.get(value, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], str(pair[0])))
    return ranked if limit is None else ranked[:limit]''',
    "rank": '''

def top_by_@f@(limit=5):
    """The @ws@ with the largest @fw@ first.

    Args:
        limit: how many to return.

    Returns:
        A list of @E@ records; those without a @fw@ are left out.
    """
    items = [item for item in repository.all_@ents@() if item.@f@ is not None]
    items.sort(key=lambda item: item.@f@, reverse=True)
    return items[:limit]


def rank_by_@f@(@e@_id):
    """Where one @w@ stands by @fw@: 1 for the largest.

    Returns:
        The rank, or None when this @w@ has no @fw@.
    """
    value = repository.get(@e@_id).@f@
    if value is None:
        return None
    return 1 + sum(1 for item in repository.all_@ents@() if item.@f@ is not None and item.@f@ > value)''',
})

PY_SERVICE_FEATURE.update({
    "sorting": '''

SORTABLE = @sortable@
"""Fields a listing may be sorted by (besides the id)."""


def listing_sorted(sort="id", page=1, size=20):
    """listing(), sorted by one field; a leading "-" sorts largest first.

    Args:
        sort: a field name, optionally prefixed with "-".
        page: which page, from 1.
        size: how many per page.

    Returns:
        One page, as paginate() gives it; rows without the field come last.

    Raises:
        ValidationError: when the field cannot be sorted by.
    """
    descending = sort.startswith("-")
    name = sort.lstrip("-")
    if name != "id" and name not in SORTABLE:
        raise ValidationError("cannot sort by this field", {"sort": sort})
    rows = [item.to_dict() for item in repository.all_@ents@()]
    present = [row for row in rows if row.get(name) is not None]
    missing = [row for row in rows if row.get(name) is None]
    present.sort(key=lambda row: row[name], reverse=descending)
    return paginate(present + missing, page, size)''',
    "query": '''

NUMBER_FIELDS = @numbers@
"""Fields compared as numbers in filters."""

FILTER = re.compile(r"^(\\w+)\\s*(>=|<=|!=|=|>|<|~)\\s*(.*)$")
"""One filter: a field, an operator and a value."""


def parse_filters(text):
    """Turn "price>=10;status=open" into (field, operator, value) triples.

    Unknown fields and malformed filters are refused, so a typo never silently matches everything.

    Args:
        text: filters separated by semicolons; "~" means "contains".

    Returns:
        A list of (field, operator, value) triples.

    Raises:
        ValidationError: for a malformed filter or an unknown field.
    """
    found = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        match = FILTER.match(part)
        if not match:
            raise ValidationError("bad filter", {"filter": part})
        name, op, raw = match.groups()
        if name not in FIELDS and name != "id":
            raise ValidationError("unknown field", {"filter": name})
        found.append((name, op, _filter_value(name, raw)))
    return found


def _filter_value(name, raw):
    """A filter value as the type stored for that field."""
    if name in NUMBER_FIELDS or name == "id":
        try:
            return float(raw)
        except ValueError:
            raise ValidationError("not a number", {name: raw}) from None
    return raw


def _matches(current, op, value):
    """Whether a stored value passes one filter."""
    if op == "~":
        return str(value).lower() in str(current).lower()
    try:
        if op == "=":
            return current == value or str(current) == str(value)
        if op == "!=":
            return current != value and str(current) != str(value)
        if op == ">":
            return current > value
        if op == ">=":
            return current >= value
        if op == "<":
            return current < value
        return current <= value
    except TypeError:
        return False


def query(text, page=1, size=20):
    """The @ws@ matching every filter, one page at a time.

    Args:
        text: filters, as parse_filters() reads them.
        page: which page, from 1.
        size: how many per page.

    Returns:
        One page, as paginate() gives it.
    """
    filters = parse_filters(text)
    rows = []
    for item in repository.all_@ents@():
        row = item.to_dict()
        if all(row.get(name) is not None and _matches(row[name], op, value) for name, op, value in filters):
            rows.append(row)
    return paginate(rows, page, size)''',
    "import": '''

LIST_FIELDS = @lists@
"""Fields holding lists; in CSV their entries are separated by semicolons."""

NUMERIC_FIELDS = @numbers@
"""Fields read as numbers from CSV."""


def _from_text(name, value):
    """One CSV cell as the value the field stores."""
    if name in LIST_FIELDS:
        return [entry for entry in value.split(";") if entry]
    if name in NUMERIC_FIELDS:
        try:
            number = float(value)
        except ValueError:
            return value
        return int(number) if number.is_integer() else number
    return value


def import_csv(text, dry_run=False):
    """Create @ws@ from CSV text whose header row names the fields.

    Every row is validated first; with dry_run nothing is stored, so a client can show the problems before
    importing for real.

    Args:
        text: the CSV text.
        dry_run: only check the rows.

    Returns:
        A dict with "created" (how many were, or would be, created) and "errors" (line number and problems).
    """
    created, errors = 0, []
    for line, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        data = {k: _from_text(k, v) for k, v in row.items() if k in FIELDS and v not in (None, "")}
        try:
            @E@.from_dict(prepare(data)).validate()
            if not dry_run:
                create(data)
        except AppError as error:
            errors.append({"line": line, "problems": error.details or {"row": error.message}})
            continue
        created += 1
    return {"created": created, "errors": errors}''',
    "cache": '''

def cached_details(@e@_id):
    """One @w@ by id, from the cache when it is there.

    Raises:
        NotFound: when there is no such @w@.
    """
    return repository.cached_get(@e@_id)


def change_cached(@e@_id, data):
    """change(), then drop the cached copy so the next read sees the change."""
    item = change(@e@_id, data)
    repository.invalidate(@e@_id)
    return item


def cache_stats():
    """Hits, misses and hit rate of the @w@ cache."""
    return repository.cache_stats()''',
})

PY_REPO_FEATURE.update({
    "cache": '''

CACHE = {}
"""Rows by id, kept until they change."""

CACHE_STATS = {"hits": 0, "misses": 0}


def cached_get(@e@_id):
    """get(), remembering the row until invalidate() is called for it.

    Args:
        @e@_id: which @w@.

    Returns:
        The @E@.

    Raises:
        NotFound: when there is no such @w@.
    """
    if @e@_id in CACHE:
        CACHE_STATS["hits"] += 1
        return @E@.from_dict(dict(CACHE[@e@_id]))
    CACHE_STATS["misses"] += 1
    item = get(@e@_id)
    CACHE[@e@_id] = item.to_dict()
    return item


def invalidate(@e@_id=None):
    """Forget one cached @w@, or every one when no id is given."""
    if @e@_id is None:
        CACHE.clear()
    else:
        CACHE.pop(@e@_id, None)


def cache_stats():
    """Cache hits, misses and the hit rate since the service started.

    Returns:
        A dict with "hits", "misses" and "rate" (0.0 when nothing was read yet).
    """
    total = CACHE_STATS["hits"] + CACHE_STATS["misses"]
    return dict(CACHE_STATS, rate=CACHE_STATS["hits"] / total if total else 0.0)''',
})

PY_ROUTE_FIELD.update({
    "get": ('''

def get_@e@_@f@(request, @e@_id):
    """GET @base@/<id>/@f@: the @fw@ of one @w@."""
    return handle(lambda: (200, {"value": service.get_@f@(@e@_id)}))''',
            '("GET", BASE + "/<id>/@f@", get_@e@_@f@)'),
    "clear": ('''

def clear_@e@_@f@(request, @e@_id):
    """DELETE @base@/<id>/@f@: remove the @fw@ of one @w@."""
    return handle(lambda: (200, to_api(service.clear_@f@(@e@_id).to_dict())))''',
              '("DELETE", BASE + "/<id>/@f@", clear_@e@_@f@)'),
    "freq": ('''

def @e@_@f@_frequencies(request):
    """GET @base@/frequencies/@f@?limit=..: how many @ws@ share each @fw@."""
    params = parse_query(request.get("query", ""))
    limit = int(params["limit"]) if params.get("limit") else None
    return 200, {"values": [{"value": value, "count": n} for value, n in service.@f@_frequencies(limit)]}''',
             '("GET", BASE + "/frequencies/@f@", @e@_@f@_frequencies)'),
    "rank": ('''

def @e@_top_by_@f@(request):
    """GET @base@/top/@f@?limit=..: the @ws@ with the largest @fw@."""
    params = parse_query(request.get("query", ""))
    items = service.top_by_@f@(int(params.get("limit") or 5))
    return 200, {"items": [to_api(item.to_dict()) for item in items]}


def @e@_rank_by_@f@(request, @e@_id):
    """GET @base@/<id>/rank/@f@: where one @w@ stands by @fw@."""
    return handle(lambda: (200, {"rank": service.rank_by_@f@(@e@_id)}))''',
             '("GET", BASE + "/top/@f@", @e@_top_by_@f@),\n    ("GET", BASE + "/<id>/rank/@f@", @e@_rank_by_@f@)'),
})

PY_ROUTE_FEATURE.update({
    "sorting": ('''

def list_@ents@_sorted(request):
    """GET @base@/sorted?sort=-field&page=..: a sorted page of @ws@."""
    params = parse_query(request.get("query", ""))
    return handle(lambda: (200, service.listing_sorted(params.get("sort") or "id", int(params.get("page") or 1))))''',
                '("GET", BASE + "/sorted", list_@ents@_sorted)'),
    "query": ('''

def query_@ents@(request):
    """GET @base@/query?filter=..: the @ws@ matching every filter (see service.parse_filters)."""
    params = parse_query(request.get("query", ""))
    return handle(lambda: (200, service.query(params.get("filter", ""), int(params.get("page") or 1))))''',
              '("GET", BASE + "/query", query_@ents@)'),
    "import": ('''

def import_@ents@(request):
    """POST @base@/import with body {"csv": "...", "dry_run": false}: create @ws@ from CSV."""
    body = request.get("body") or {}
    result = service.import_csv(body.get("csv", ""), bool(body.get("dry_run")))
    return (200 if not result["errors"] else 207), result''',
               '("POST", BASE + "/import", import_@ents@)'),
    "cache": ('''

def @e@_cache_stats(request):
    """GET @base@/cache-stats: how well the @w@ cache is doing."""
    return 200, service.cache_stats()''',
              '("GET", BASE + "/cache-stats", @e@_cache_stats)'),
})

PY_TEST_FIELD.update({
    "get": '''


def test_get_@f@():
    item = _new(@n@)
    assert service.get_@f@(item.id) == item.@f@''',
    "many": '''


def test_set_@f@_for_many():
    first, second = _new(@n@), _new(@n2@)
    updated = service.set_@f@_for_many([first.id, second.id], @value@)
    assert [item.id for item in updated] == [first.id, second.id]''',
    "freq": '''


def test_@f@_frequencies():
    _new(@n@)
    ranked = service.@f@_frequencies(limit=3)
    assert ranked and len(ranked) <= 3 and ranked[0][1] >= ranked[-1][1]''',
    "rank": '''


def test_rank_by_@f@():
    item = _new(@n@)
    assert service.rank_by_@f@(item.id) >= 1
    assert len(service.top_by_@f@(1)) == 1''',
    "check": '''


def test_check_@f@():
    assert @E@.check_@f@(SAMPLE["@f@"]) is None
    assert @E@.check_@f@(None) is None
    assert @E@.check_@f@(object())''',
})

PY_TEST_FEATURE.update({
    "sorting": '''


def test_listing_sorted():
    _new(@n@)
    assert service.listing_sorted("-id")["total"] >= 1
    with pytest.raises(ValidationError):
        service.listing_sorted("no_such_field")''',
    "query": '''


def test_query():
    _new(@n@)
    assert service.query("")["total"] >= 1
    assert service.query("id>=1")["total"] >= 1
    with pytest.raises(ValidationError):
        service.query("no_such_field=1")
    with pytest.raises(ValidationError):
        service.query("??")''',
    "import": '''


def test_import_csv():
    row = dict(SAMPLE, @sf@=_unique(@n@))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(list(row))
    writer.writerow([";".join(value) if isinstance(value, list) else value for value in row.values()])
    assert service.import_csv(buffer.getvalue(), dry_run=True) == {"created": 1, "errors": []}
    assert service.import_csv(buffer.getvalue())["created"] == 1''',
    "cache": '''


def test_cache():
    item = _new(@n@)
    service.cached_details(item.id)
    service.cached_details(item.id)
    assert service.cache_stats()["hits"] >= 1
    assert service.change_cached(item.id, {}).id == item.id''',
})

JS_SERVICE_FIELD.update({
    "get": '''
/**
 * The @fw@ of one @w@.
 * @param id which @w@.
 * @throws NotFound when there is no such @w@.
 */
export function get@F@(id@:number@) {
  return repository.get(id).@f@;
}
''',
    "many": '''
/**
 * Give several @ws@ the same @fw@.
 * @param ids the @ws@ to change.
 * @param value the new @fw@.
 * @returns the updated records, in the order of ids.
 */
export function set@F@ForMany(ids@:number[]@, value@:any@) {
  return ids.map(id => set@F@(id, value));
}
''',
    "freq": '''
/**
 * How many @ws@ share each @fw@, most common first.
 * @param limit keep only this many values, or all of them when undefined.
 * @returns [value, count] pairs.
 */
export function @cf@Frequencies(limit@:number | undefined@ = undefined) {
  const counts = new Map();
  for (const item of repository.all@Ents@()) {
    const value = item.@f@;
    if (value == null || value === '') continue;
    counts.set(value, (counts.get(value) || 0) + 1);
  }
  const ranked = [...counts.entries()].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
  return limit === undefined ? ranked : ranked.slice(0, limit);
}
''',
    "rank": '''
/**
 * The @ws@ with the largest @fw@ first.
 * @param limit how many to return.
 * @returns the records; those without a @fw@ are left out.
 */
export function topBy@F@(limit = 5) {
  return repository.all@Ents@()
    .filter((item@:any@) => item.@f@ != null)
    .sort((a@:any@, b@:any@) => b.@f@ - a.@f@)
    .slice(0, limit);
}

/**
 * Where one @w@ stands by @fw@: 1 for the largest.
 * @param id which @w@.
 * @returns the rank, or null when this @w@ has no @fw@.
 */
export function rankBy@F@(id@:number@) {
  const value = repository.get(id).@f@;
  if (value == null) return null;
  return 1 + repository.all@Ents@().filter((item@:any@) => item.@f@ != null && item.@f@ > value).length;
}
''',
})

JS_SERVICE_FEATURE.update({
    "sorting": '''
/** Fields a listing may be sorted by (besides the id). */
export const SORTABLE = @sortable@;

/**
 * listing(), sorted by one field; a leading "-" sorts largest first.
 * @param sort a field name, optionally prefixed with "-".
 * @param page which page, from 1.
 * @param size how many per page.
 * @returns one page, as paginate() gives it; rows without the field come last.
 * @throws ValidationError when the field cannot be sorted by.
 */
export function listingSorted(sort = 'id', page = 1, size = 20) {
  const descending = sort.startsWith('-');
  const name = sort.replace(/^-+/, '');
  if (name !== 'id' && !SORTABLE.includes(name)) throw new ValidationError('cannot sort by this field', { sort });
  const rows = repository.all@Ents@();
  const present = rows.filter((row@:any@) => row[name] != null);
  present.sort((a@:any@, b@:any@) => (a[name] < b[name] ? -1 : a[name] > b[name] ? 1 : 0) * (descending ? -1 : 1));
  return paginate([...present, ...rows.filter((row@:any@) => row[name] == null)], page, size);
}
''',
    "query": '''
/** Fields compared as numbers in filters. */
export const NUMBER_FIELDS@:string[]@ = @numbers@;

/** One filter: a field, an operator and a value. */
const FILTER = /^(\\w+)\\s*(>=|<=|!=|=|>|<|~)\\s*(.*)$/;

/**
 * Turn "price>=10;status=open" into [field, operator, value] triples.
 * Unknown fields and malformed filters are refused, so a typo never silently matches everything.
 * @param text filters separated by semicolons; "~" means "contains".
 * @returns the triples.
 * @throws ValidationError for a malformed filter or an unknown field.
 */
export function parseFilters(text@:string@) {
  const found@:any[]@ = [];
  for (const raw of String(text || '').split(';')) {
    const part = raw.trim();
    if (!part) continue;
    const match = FILTER.exec(part);
    if (!match) throw new ValidationError('bad filter', { filter: part });
    const [, name, op, value] = match;
    if (!FIELDS.includes(name) && name !== 'id') throw new ValidationError('unknown field', { filter: name });
    found.push([name, op, filterValue(name, value)]);
  }
  return found;
}

/** A filter value as the type stored for that field. */
function filterValue(name@:string@, raw@:string@) {
  if (!NUMBER_FIELDS.includes(name) && name !== 'id') return raw;
  const number = Number(raw);
  if (Number.isNaN(number)) throw new ValidationError('not a number', { [name]: raw });
  return number;
}

/** Whether a stored value passes one filter. */
function matches(current@:any@, op@:string@, value@:any@) {
  switch (op) {
    case '~': return String(current).toLowerCase().includes(String(value).toLowerCase());
    case '=': return current === value || String(current) === String(value);
    case '!=': return current !== value && String(current) !== String(value);
    case '>': return current > value;
    case '>=': return current >= value;
    case '<': return current < value;
    default: return current <= value;
  }
}

/**
 * The @ws@ matching every filter, one page at a time.
 * @param text filters, as parseFilters() reads them.
 * @param page which page, from 1.
 * @param size how many per page.
 * @returns one page, as paginate() gives it.
 */
export function query(text@:string@, page = 1, size = 20) {
  const filters = parseFilters(text);
  const rows = repository.all@Ents@().filter((row@:any@) => filters.every(([name, op, value]) => row[name] != null && matches(row[name], op, value)));
  return paginate(rows, page, size);
}
''',
    "import": '''
/** Fields holding lists; in CSV their entries are separated by semicolons. */
export const LIST_FIELDS@:string[]@ = @lists@;

/** Fields read as numbers from CSV. */
export const NUMERIC_FIELDS@:string[]@ = @numbers@;

/**
 * Split one CSV line into cells, honouring double quotes.
 * @param line one line of CSV.
 * @returns the cells.
 */
export function splitCsvLine(line@:string@) {
  const cells@:string[]@ = [];
  let cell = '';
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') {
      cells.push(cell);
      cell = '';
    } else cell += ch;
  }
  cells.push(cell);
  return cells;
}

/** One CSV cell as the value the field stores. */
function fromText(name@:string@, value@:string@) {
  if (LIST_FIELDS.includes(name)) return value.split(';').filter(Boolean);
  if (NUMERIC_FIELDS.includes(name) && value.trim() !== '' && !Number.isNaN(Number(value))) return Number(value);
  return value;
}

/**
 * Create @ws@ from CSV text whose header row names the fields.
 * Every row is validated first; with dryRun nothing is stored, so a client can show the problems before
 * importing for real.
 * @param text the CSV text.
 * @param dryRun only check the rows.
 * @returns how many were (or would be) created, and each failing line with its problems.
 */
export function importCsv(text@:string@, dryRun = false) {
  const [header, ...lines] = String(text || '').split(/\\r?\\n/).filter(line => line.trim());
  const errors@:any[]@ = [];
  let created = 0;
  if (!header) return { created, errors };
  const names = splitCsvLine(header);
  lines.forEach((line, index) => {
    const cells = splitCsvLine(line);
    const data@:Record<string, any>@ = {};
    names.forEach((name, i) => {
      if (FIELDS.includes(name) && cells[i] !== undefined && cells[i] !== '') data[name] = fromText(name, cells[i]);
    });
    try {
      validate@E@(prepare(data));
      if (!dryRun) create(data);
      created++;
    } catch (error) {
      if (!(error instanceof AppError)) throw error;
      errors.push({ line: index + 2, problems: error.details });
    }
  });
  return { created, errors };
}
''',
    "cache": '''
/**
 * One @w@ by id, from the cache when it is there.
 * @param id which @w@.
 * @throws NotFound when there is no such @w@.
 */
export function cachedDetails(id@:number@) {
  return repository.cachedGet(id);
}

/** change(), then drop the cached copy so the next read sees the change. */
export function changeCached(id@:number@, input@:Record<string, any>@) {
  const item = change(id, input);
  repository.invalidate(id);
  return item;
}

/** Hits, misses and hit rate of the @w@ cache. */
export function cacheStats() {
  return repository.cacheStats();
}
''',
})

JS_REPO_FEATURE.update({
    "cache": '''
/** Rows by id, kept until they change. */
const CACHE = new Map();
const CACHE_STATS = { hits: 0, misses: 0 };

/**
 * get(), remembering the row until invalidate() is called for it.
 * @param id which @w@.
 * @returns the record.
 * @throws NotFound when there is no such @w@.
 */
export function cachedGet(id@:number@) {
  if (CACHE.has(id)) {
    CACHE_STATS.hits++;
    return make@E@({ ...CACHE.get(id) });
  }
  CACHE_STATS.misses++;
  const item = get(id);
  CACHE.set(id, { ...item });
  return item;
}

/** Forget one cached @w@, or every one when no id is given. */
export function invalidate(id@:number | undefined@ = undefined) {
  if (id === undefined) CACHE.clear();
  else CACHE.delete(id);
}

/**
 * Cache hits, misses and the hit rate since the service started.
 * @returns hits, misses and rate (0 when nothing was read yet).
 */
export function cacheStats() {
  const total = CACHE_STATS.hits + CACHE_STATS.misses;
  return { ...CACHE_STATS, rate: total ? CACHE_STATS.hits / total : 0 };
}
''',
})

JS_ROUTE_FIELD.update({
    "get": ('''
/** GET @base@/<id>/@f@: the @fw@ of one @w@. */
export function get@E@@F@(request@:Record<string, any>@, id@:number@) {
  return handle(() => [200, { value: service.get@F@(id) }]);
}
''', "['GET', `${BASE}/<id>/@f@`, get@E@@F@]"),
    "clear": ('''
/** DELETE @base@/<id>/@f@: remove the @fw@ of one @w@. */
export function clear@E@@F@(request@:Record<string, any>@, id@:number@) {
  return handle(() => [200, toApi(service.clear@F@(id))]);
}
''', "['DELETE', `${BASE}/<id>/@f@`, clear@E@@F@]"),
    "freq": ('''
/** GET @base@/frequencies/@f@?limit=..: how many @ws@ share each @fw@. */
export function @ce@@F@Frequencies(request@:Record<string, any>@) {
  const params = parseQuery(request.query || '');
  const limit = params.limit ? Number(params.limit) : undefined;
  return [200, { values: service.@cf@Frequencies(limit).map(([value, count]) => ({ value, count })) }];
}
''', "['GET', `${BASE}/frequencies/@f@`, @ce@@F@Frequencies]"),
    "rank": ('''
/** GET @base@/top/@f@?limit=..: the @ws@ with the largest @fw@. */
export function @ce@TopBy@F@(request@:Record<string, any>@) {
  const params = parseQuery(request.query || '');
  return [200, { items: service.topBy@F@(Number(params.limit || 5)).map(toApi) }];
}

/** GET @base@/<id>/rank/@f@: where one @w@ stands by @fw@. */
export function @ce@RankBy@F@(request@:Record<string, any>@, id@:number@) {
  return handle(() => [200, { rank: service.rankBy@F@(id) }]);
}
''', "['GET', `${BASE}/top/@f@`, @ce@TopBy@F@],\n  ['GET', `${BASE}/<id>/rank/@f@`, @ce@RankBy@F@]"),
})

JS_ROUTE_FEATURE.update({
    "sorting": ('''
/** GET @base@/sorted?sort=-field&page=..: a sorted page of @ws@. */
export function list@Ents@Sorted(request@:Record<string, any>@) {
  const params = parseQuery(request.query || '');
  return handle(() => [200, service.listingSorted(params.sort || 'id', Number(params.page || 1))]);
}
''', "['GET', `${BASE}/sorted`, list@Ents@Sorted]"),
    "query": ('''
/** GET @base@/query?filter=..: the @ws@ matching every filter (see service.parseFilters). */
export function query@Ents@(request@:Record<string, any>@) {
  const params = parseQuery(request.query || '');
  return handle(() => [200, service.query(params.filter || '', Number(params.page || 1))]);
}
''', "['GET', `${BASE}/query`, query@Ents@]"),
    "import": ('''
/** POST @base@/import with body {"csv": "...", "dryRun": false}: create @ws@ from CSV. */
export function import@Ents@(request@:Record<string, any>@) {
  const body = request.body || {};
  const result = service.importCsv(body.csv || '', Boolean(body.dryRun));
  return [result.errors.length ? 207 : 200, result];
}
''', "['POST', `${BASE}/import`, import@Ents@]"),
    "cache": ('''
/** GET @base@/cache-stats: how well the @w@ cache is doing. */
export function @ce@CacheStats(request@:Record<string, any>@) {
  return [200, service.cacheStats()];
}
''', "['GET', `${BASE}/cache-stats`, @ce@CacheStats]"),
})

JS_TEST_FIELD.update({
    "get": '''
test('get @fw@', () => {
  const item = fresh(@n@);
  assert.deepEqual(service.get@F@(item.id), item.@f@);
});
''',
    "many": '''
test('set @fw@ for many', () => {
  const first = fresh(@n@);
  const second = fresh(@n2@);
  const updated = service.set@F@ForMany([first.id, second.id], @value@);
  assert.deepEqual(updated.map((item@:any@) => item.id), [first.id, second.id]);
});
''',
    "freq": '''
test('@fw@ frequencies', () => {
  fresh(@n@);
  const ranked = service.@cf@Frequencies(3);
  assert.ok(ranked.length >= 1 && ranked.length <= 3 && ranked[0][1] >= ranked.at(-1)[1]);
});
''',
    "rank": '''
test('rank by @fw@', () => {
  const item = fresh(@n@);
  assert.ok(service.rankBy@F@(item.id) >= 1);
  assert.equal(service.topBy@F@(1).length, 1);
});
''',
    "check": '''
test('check @fw@', () => {
  assert.equal(model.check@E@@F@(SAMPLE.@f@), null);
  assert.equal(model.check@E@@F@(null), null);
  assert.ok(model.check@E@@F@({}));
});
''',
})

JS_TEST_FEATURE.update({
    "sorting": '''
test('listing sorted', () => {
  fresh(@n@);
  assert.ok(service.listingSorted('-id').total >= 1);
  assert.throws(() => service.listingSorted('no_such_field'));
});
''',
    "query": '''
test('query', () => {
  fresh(@n@);
  assert.ok(service.query('').total >= 1);
  assert.ok(service.query('id>=1').total >= 1);
  assert.throws(() => service.query('no_such_field=1'));
  assert.throws(() => service.query('??'));
});
''',
    "import": '''
test('import csv', () => {
  const row@:Record<string, any>@ = { ...SAMPLE, @sf@: unique(@n@) };
  const cell = (value@:any@) => {
    const text = Array.isArray(value) ? value.join(';') : String(value);
    return /[",]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const text = `${Object.keys(row).join(',')}\\n${Object.values(row).map(cell).join(',')}\\n`;
  assert.deepEqual(service.importCsv(text, true), { created: 1, errors: [] });
  assert.equal(service.importCsv(text).created, 1);
});
''',
    "cache": '''
test('cache', () => {
  const item = fresh(@n@);
  service.cachedDetails(item.id);
  service.cachedDetails(item.id);
  assert.ok(service.cacheStats().hits >= 1);
  assert.equal(service.changeCached(item.id, {}).id, item.id);
});
''',
})

API_TESTS = {
    "set": [("OTHER", "", 200)], "get": [(None, "", 200)], "clear": [(None, "", 200)],
    "numeric": [(None, "", 200), (None, "low=0", 200)], "search": [(None, "q=@query@", 200)],
    "tags": [(None, "", 200)], "status": [("TO", "", 200)], "freq": [(None, "limit=2", 200)],
    "rank": [(None, "limit=2", 200), (None, "", 200)],
    "details": [(None, "", 200)], "check": [("SAMPLE", "", 200)], "report": [(None, "", 200)],
    "bulk": [("BULK", "", 201)], "export": [(None, "", 200)], "completeness": [(None, "", 200)],
    "audit": [(None, "", 200)], "archive": [(None, "", 200)], "history": [(None, "", 200)],
    "duplicates": [(None, "", 200)], "sorting": [(None, "sort=-id", 200)], "query": [(None, "filter=id%3E%3D1", 200)],
    "import": [("CSV", "", 200)], "cache": [(None, "", 200)],
}
"""For each route, per handler: the request body (a token), the query string and the status a client gets."""

PY_API_TEST = '''


def test_api_@handler@():
    @setup@
    status, _ = routes.@handler@({"query": "@query@", "body": @body@}@args@)
    assert status == @status@'''

JS_API_TEST = '''
test('api @handler@', () => {
  @setup@
  const [status] = routes.@handler@({ query: '@query@', body: @body@ }@args@);
  assert.equal(status, @status@);
});
'''


# Input: entries (str), language (str)
# Output: list[tuple[str, str]]
# Processing: The (path pattern, handler name) pairs in one feature's route table entries.
# Changed by: Claude
# Date: 2026-12-21
def _handlers(entries: str, language: str) -> list[tuple[str, str]]:
    if language == "python":
        return re.findall(r'BASE \+ "([^"]*)", (\w+)\)', entries)
    return re.findall(r"\$\{BASE\}([^`]*)`, (\w+)\]", entries)


# Input: key (str), entries (str), values (dict), language (str), ts (bool), number (callable), other (object)
# Output: list[str]
# Processing: An API test for each handler of one feature's routes: call it as the router would, check the status.
# Changed by: Claude
# Date: 2026-12-21
def api_tests(key: str, entries: str, values: dict, language: str, ts: bool, number, other) -> list[str]:
    out = []
    sf = values["sf"]
    for (path, handler), (token, query, status) in zip(_handlers(entries, language), API_TESTS[key]):
        n, n2 = number(), number()
        if language == "python":
            bodies = {None: "{}", "OTHER": "{" + f'"value": {other!r}' + "}", "TO": '{"to": "done"}',
                      "SAMPLE": f"dict(SAMPLE, {sf}=_unique({n2}))",
                      "BULK": '{"items": [' + f"dict(SAMPLE, {sf}=_unique({n2}))" + "]}", "CSV": '{"csv": ""}'}
            setup = f"item = _new({n})" if "<id>" in path else f"_new({n})"
            template = PY_API_TEST
        else:
            bodies = {None: "{}", "OTHER": "{ value: " + json.dumps(other) + " }", "TO": "{ to: 'done' }",
                      "SAMPLE": f"{{ ...SAMPLE, {sf}: unique({n2}) }}",
                      "BULK": f"{{ items: [{{ ...SAMPLE, {sf}: unique({n2}) }}] }}", "CSV": "{ csv: '' }"}
            setup = f"const item = fresh({n});" if "<id>" in path else f"fresh({n});"
            template = JS_API_TEST
        out.append(fill(template, {"handler": handler, "setup": setup, "body": bodies[token], "status": status,
                                   "query": fill(query, values), "args": ", item.id" if "<id>" in path else ""}, ts))
    return out


# Input: sf_kind (str), sf (str), entity (str)
# Output: str
# Processing: JavaScript expression for a search-field value unique to test number n.
# Changed by: Claude
# Date: 2026-12-21
def _js_unique(sf_kind: str, sf: str, entity: str) -> str:
    if sf_kind == "email":
        return f"`user${{n}}.{entity}@example.com`"
    if sf_kind in NUMERIC:
        return "1000 + n"
    return f"`${{SAMPLE.{sf}}} ${{n}}`"


# Input: entity, ents, fields, search_field, level, files (dict[str, str]), ts (bool), x (str)
# Output: dict[str, str]
# Processing: Grow one JavaScript/TypeScript entity's model, repository, service, routes and tests by its maturity.
# Changed by: Claude
# Date: 2026-12-21
def grow_script(entity: str, ents: str, fields: list[tuple[str, str]], search_field: str, level: float,
                files: dict[str, str], ts: bool, x: str) -> dict[str, str]:
    p, features, n = _start(entity, ents, fields, search_field, level)
    v, kinds = p["values"], p["kinds"]
    model, repo, service, routes, test = (files[k] for k in files)
    checks = []
    for f, k in p["fields"]:
        rule, limit = _rule(k)
        checks.append(fill(JS_MODEL_CHECK, {**_with_field(v, f), "rule": fill(JS_RULES[rule], {"limit": limit}, ts)}, ts))
    if checks:
        listed = ", ".join(f"{f}: check{v['E']}{_pascal(f)}" for f, _ in p["fields"])
        checks.append(fill(JS_MODEL_PROBLEMS, {**v, "checks": listed}, ts))
    model = model.rstrip("\n") + "\n" + fill(JS_MODEL, v, ts) + "".join(checks)
    repo_add, svc_add, route_add, table, test_add = [], [], [], [], []
    for f, k in p["fields"]:
        fv = {**_with_field(v, f), "query": QUERY_FOR_KIND.get(k, "")}
        for r in repo_features(k):
            if not (r == "find" and f == search_field):
                repo_add.append(fill(JS_REPO_FIELD[r], fv, ts))
        other = _test_value(k, entity)
        for s in field_features(k):
            if s in ("set", "many", "clear") and f == search_field:
                continue
            if s != "check":
                svc_add.append(fill(JS_SERVICE_FIELD[s], fv, ts))
            check = (f"assert.deepEqual(updated.{f}, {json.dumps(other)});" if k in KEEPS_VALUE
                     else f"assert.ok(updated.{f} != null);")
            test_add.append(fill(JS_TEST_FIELD[s], {**fv, "n": n(), "n2": n(), "value": json.dumps(other),
                                                    "assert_set": check}, ts))
            if s in JS_ROUTE_FIELD:
                code, entries = JS_ROUTE_FIELD[s]
                route_add.append(fill(code, fv, ts))
                table.append(fill(entries, fv, ts))
                test_add += api_tests(s, fill(entries, fv, ts), fv, "javascript", ts, n, other)
    bad = _bad_value(fields)
    for feature in features:
        if feature in JS_REPO_FEATURE:
            repo_add.append(fill(JS_REPO_FEATURE[feature], v, ts))
        svc_add.append(fill(JS_SERVICE_FEATURE[feature], v, ts))
        extra = {"n": n(), "n2": n()}
        if feature == "check":
            extra["check_bad"] = (f"assert.ok('{bad[0]}' in service.check({{ ...SAMPLE, {bad[0]}: {json.dumps(bad[1])} }}));"
                                  if bad else "assert.equal(typeof service.check({}), 'object');")
        if feature == "bulk":
            extra["bulk_bad"] = (f"{{ ...SAMPLE, {bad[0]}: {json.dumps(bad[1])} }}" if bad
                                 else f"{{ ...SAMPLE, {search_field}: unique({extra['n2']}) }}")
            extra["bulk_created"], extra["bulk_errors"] = (1, 1) if bad else (2, 0)
        test_add.append(fill(JS_TEST_FEATURE[feature], {**v, **extra}, ts))
        if feature in JS_ROUTE_FEATURE:
            code, entries = JS_ROUTE_FEATURE[feature]
            route_add.append(fill(code, v, ts))
            table.append(fill(entries, v, ts))
            test_add += api_tests(feature, fill(entries, v, ts), v, "javascript", ts, n, None)
    if repo_add:
        repo = repo.rstrip("\n") + "\n" + "".join(repo_add)
    if svc_add:
        service = service.replace(f"import {{ Conflict }} from '../../errors{x}';",
                                  f"import {{ AppError, Conflict, NotFound, ValidationError }} from '../../errors{x}';", 1)
        service = service.replace(f"import {{ FIELDS, make{v['E']}, validate{v['E']} }}",
                                  f"import {{ FIELDS, PRIVATE_FIELDS, make{v['E']}, missing{v['E']}Fields, "
                                  f"public{v['E']}, {v['ce']}Differences, validate{v['E']} }}", 1)
        service = service.rstrip("\n") + "\n" + "".join(svc_add)
    if route_add:
        routes = routes.replace(f"import {{ pageLinks }} from '../../pagination{x}';",
                                f"import {{ pageLinks }} from '../../pagination{x}';\n"
                                f"import {{ parseQuery }} from '../../utils/web{x}';", 1)
        routes = routes.rstrip("\n") + "\n" + "".join(route_add) + "\nROUTES.push(\n  " + ",\n  ".join(table) + ",\n);\n"
    if test_add:
        service_import = re.search(r"import \* as service from '(\.\./\.\./src/\w+/)services/(\w+)Service(\.\w+)';", test)
        where, name, ext = service_import.groups()
        test = test.replace(service_import.group(0), service_import.group(0) +
                            f"\nimport * as routes from '{where}routes/{name}Routes{ext}';"
                            f"\nimport * as model from '{where}models/{name}{ext}';", 1)
        head = fill(JS_TEST_HEAD, {**v, "unique": _js_unique(kinds[search_field], search_field, entity)}, ts)
        test = test.rstrip("\n") + "\n" + head + "".join(test_add)
    return dict(zip(files, (model, repo, service, routes, test)))


# ============================================================================ helpers grouped in modules


# Input: keys (list[str]), language (str)
# Output: tuple[str, dict[str, list[int]]]
# Processing: One utility module holding several helpers: imports hoisted to the top, and each helper's line range.
# Changed by: Claude
# Date: 2026-12-21
def helper_module_text(module: str, keys: list[str], language: str) -> tuple[str, dict[str, list[int]]]:
    from ml.evaluation.project_bench.catalog import BY_KEY, reference

    imports, bodies = [], []
    for key in keys:
        code, _ = reference(BY_KEY[key], language)
        body = []
        for line in code.splitlines():
            if language == "python" and line.startswith(("import ", "from ")):
                if line not in imports:
                    imports.append(line)
            else:
                body.append(line)
        text = "\n".join(body).strip("\n")
        bodies.append((key, text if language == "python" else "export " + text))
    if language == "python":
        head = [f'"""General-purpose {module} helpers used across the service."""', ""]
        if imports:
            head += sorted(imports) + [""]
        gap = 2
    else:
        head = [f"// General-purpose {module} helpers used across the service.", ""]
        gap = 1
    lines = head[:]
    ranges = {}
    for key, text in bodies:
        lines += [""] * (gap if lines[-1:] != [""] else gap - 1)
        start = len(lines) + 1
        lines += text.splitlines()
        ranges[key] = [start, len(lines)]
    return "\n".join(lines) + "\n", ranges


# Input: text (str), language (str)
# Output: str
# Processing: Point imports of one-helper-per-file modules at the grouped utility modules instead.
# Changed by: Claude
# Date: 2026-12-21
def regroup_imports(text: str, language: str) -> str:
    from ml.evaluation.project_bench.catalog import BY_KEY

    if language == "python":
        return re.sub(r"(from \w+\.utils\.)(\w+)( import )", lambda m: m.group(1) + helper_module(m.group(2)) + m.group(3)
                      if m.group(2) in BY_KEY else m.group(0), text)
    by_js = {h.js_name: k for k, h in BY_KEY.items()}
    return re.sub(r"(utils/)(\w+)(\.(?:js|ts)')", lambda m: m.group(1) + helper_module(by_js[m.group(2)]) + m.group(3)
                  if m.group(2) in by_js else m.group(0), text)
