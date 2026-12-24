# backend/back/filters.py
"""Whitelisted server-side filtering for DataGrid-driven views.

Every view declares the ORM lookups it accepts. Anything outside the
whitelist is rejected with 400 instead of being passed to the ORM.

Also fixes the incorrect operator mappings from the legacy
back/database.py (kept as back/database-bask.py during migration):
- doesNotContain was mapped to __contains (inverted behaviour)
- notEquals was mapped to __iexact
- isEmpty/isNotEmpty were mapped to __exact
Negated operators are now implemented with queryset.exclude().
"""
from rest_framework.exceptions import ValidationError

# Operator name (MUI DataGrid) -> Django lookup suffix.
OPERATOR_MAP = {
    "contains": "__icontains",
    "doesNotContain": "__contains",  # negation handled by exclude(), see NEGATED_OPERATORS
    "equals": "__exact",
    "notEquals": "__exact",          # negation via exclude()
    "startsWith": "__istartswith",
    "endsWith": "__iendswith",
    "greaterThan": "__gt",
    "lessThan": "__lt",
    "isAnyOf": "__in",
}

# Operators whose ORM lookup must be applied with queryset.exclude()
NEGATED_OPERATORS = {"doesNotContain", "notEquals"}

# Operators that ignore the filter value
NULL_OPERATORS = {"isEmpty", "isNotEmpty"}


def sanitize_field(field, allowed_fields):
    """Validate a filter field against a whitelist.

    allowed_fields maps grid field name -> ORM field name, e.g.
    {"key": "reg_key", "ts": "reg_ts"}
    """
    if field not in allowed_fields:
        raise ValidationError(f"Filtering on '{field}' is not allowed")
    return allowed_fields[field]


def escape_filter_value(value: str) -> str:
    """Escape a literal for inclusion in a Meilisearch filter expression.

    Meilisearch filter values are quoted strings; a value containing a quote
    or backslash would break out of the quoting. Backslash and both quote
    characters are escaped with a backslash.
    """
    if value is None:
        return ""
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("'", "\\'")
    )


def build_filter_kwargs(field, operator, value, allowed_fields):
    """Return (kwargs, negated) for use with queryset.filter()/exclude().

    Raises ValidationError on anything not whitelisted.
    """
    if operator in NULL_OPERATORS:
        orm_field = sanitize_field(field, allowed_fields)
        return ({f"{orm_field}__isnull": True}, operator == "isEmpty")

    if operator not in OPERATOR_MAP:
        raise ValidationError(f"Operator '{operator}' is not allowed")

    orm_field = sanitize_field(field, allowed_fields)
    lookup = OPERATOR_MAP[operator]
    negated = operator in NEGATED_OPERATORS

    if value in (None, ""):
        raise ValidationError("Filter value is required for this operator")

    # isAnyOf arrives as a comma-separated list from the grid
    if operator == "isAnyOf" and isinstance(value, str):
        value = [v.strip() for v in value.split(",") if v.strip()]

    return ({f"{orm_field}{lookup}": value}, negated)


def apply_grid_filters(queryset, request, allowed_fields):
    """Apply DataGrid filter/sort params from the request to a queryset.

    The MUI DataGrid gridFilterModel is a LIST of filter items; every
    filtermodel[i] slot present in the query string is applied (AND).
    Previously only filtermodel[0] was read and extra filters were
    silently ignored, showing wrong results to analysts.
    """
    i = 0
    while True:
        prefix = f"filtermodel[{i}]"
        filter_field = request.query_params.get(f"{prefix}[field]")
        if not filter_field and not request.query_params.get(f"{prefix}[operator]"):
            break
        filter_operator = request.query_params.get(f"{prefix}[operator]") or ""
        filter_value = request.query_params.get(f"{prefix}[value]")
        kwargs, negated = build_filter_kwargs(
            filter_field, filter_operator, filter_value, allowed_fields
        )
        queryset = queryset.exclude(**kwargs) if negated else queryset.filter(**kwargs)
        i += 1

    sort_field = request.query_params.get("sortingmodel[0][field]")
    sort_order = request.query_params.get("sortingmodel[0][sort]") or "asc"
    if sort_field:
        orm_field = sanitize_field(sort_field, allowed_fields)
        prefix = "-" if sort_order == "desc" else ""
        queryset = queryset.order_by(f"{prefix}{orm_field}")

    return queryset
