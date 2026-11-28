# backend/back/database.py
"""DEPRECATED — superseded by back/filters.py (sprint 1).

The original ConvertOperator mapped operators incorrectly
(doesNotContain -> __contains, isEmpty -> __exact) and enabled ORM
injection through unchecked filter fields. No view imports this module
anymore; kept only as a historical marker until cleanup, then removable.
"""
