# Copyright 2026 Oaktreeapps
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The two A2UI v1.0 catalogs the app draws a screen from.

A2UI v1.0 lets one screen mix components from several catalogs:

  * the basic catalog (Text, Row, Button, ...): every screen is created with
    it (createSurface.catalogId), so a basic component names no catalog;
  * VitalLoop's own catalog (the vitals cards, the body map, IconBadge, ...
    and the function "count"): a component of it says so with "@catalogId",
    and a function call that uses "count" with "catalogId".

The app has the same two ids in lib/catalog/vitalloop_catalog.dart
(basicCatalogId and vitalLoopCatalogId), and can't draw a component whose
catalog it doesn't know: A2UI v1.0 has no fallback catalog.

The templates in flows/ carry these ids, so each one is a complete screen.
Gemini doesn't have to copy them: it once shortened a long id (to
".../v1_0/catalog.json"), and every id it writes makes a screen slower to
generate. So the templates Gemini reads have VitalLoop's ids taken out
(template_for_llm), and name_catalogs() writes them on every screen before
the app gets it. Which components and calls get one is a rule, not
something Gemini decides.
"""

import json
import re

from screens import list_flows
from screens import load_screens

# The A2UI v1.0 basic catalog: the catalog of every createSurface.
BASIC_CATALOG_ID = (
    "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
)

# VitalLoop's own catalog (vitalLoopCatalogId in the app).
CUSTOM_CATALOG_ID = (
    "https://github.com/oaktreeapps/vital-loop/catalogs/v1_0/catalog.json"
)

# The functions only VitalLoop's catalog has. A call that uses one, also
# inside a "${...}" expression, runs in that catalog.
CUSTOM_FUNCTIONS = ("count",)

# The component types of VitalLoop's catalog, read once from the templates;
# see custom_component_types().
_custom_types: frozenset[str] | None = None


def custom_component_types() -> frozenset[str]:
    """Returns the component types that belong to VitalLoop's catalog.

    They are the types the templates mark with "@catalogId", so a new custom
    component only has to be marked there. Read once, then remembered.
    """
    global _custom_types
    if _custom_types is None:
        found = set()
        for flow in list_flows():
            for screen in load_screens(flow).values():
                _collect_custom_types(json.loads(screen), found)
        _custom_types = frozenset(found)
    return _custom_types


def _collect_custom_types(node, found: set[str]) -> None:
    """Adds to [found] the type of every component in [node] that names
    VitalLoop's catalog."""
    if isinstance(node, list):
        for item in node:
            _collect_custom_types(item, found)
    elif isinstance(node, dict):
        if node.get("@catalogId") == CUSTOM_CATALOG_ID and isinstance(
            node.get("component"), str
        ):
            found.add(node["component"])
        for value in node.values():
            _collect_custom_types(value, found)


def name_catalogs(node):
    """Writes the catalog ids a screen needs, wherever Gemini lost them.

    In [node] (any parsed JSON value of a screen):
      * a component of VitalLoop's catalog gets "@catalogId";
      * a function call that uses one of CUSTOM_FUNCTIONS gets "catalogId".
    Everything else stays as it is. Returns a new value; [node] itself is
    not changed. (The createSurface's own catalogId is set where the message
    is sent, see streaming.py.)
    """
    if isinstance(node, list):
        return [name_catalogs(item) for item in node]
    if not isinstance(node, dict):
        return node

    named = {key: name_catalogs(value) for key, value in node.items()}
    if named.get("component") in custom_component_types() and "id" in named:
        named = _with_key_after(
            named, "component", "@catalogId", CUSTOM_CATALOG_ID
        )
    if isinstance(named.get("@call"), str) and _uses_custom_function(named):
        named = _with_key_after(named, "@call", "catalogId", CUSTOM_CATALOG_ID)
    return named


# A line of a template's JSON text that names VitalLoop's catalog, on a
# component or a call: with the comma after it, or, as the last key of its
# object, with the comma before it.
_CATALOG_NAME_LINE = re.compile(
    r'\n[ \t]*"@?catalogId": "%(id)s",(?=\n)|,\n[ \t]*"@?catalogId": "%(id)s"(?=\n)'
    % {"id": re.escape(CUSTOM_CATALOG_ID)}
)


def template_for_llm(screen: str) -> str:
    """Returns the template text [screen] as Gemini reads it: the same
    text, line for line, without the lines that name VitalLoop's catalog.

    name_catalogs() of what it parses to is the template again.
    """
    return _CATALOG_NAME_LINE.sub("", screen)


def _uses_custom_function(call: dict) -> bool:
    """Whether the function [call] is, or has in an expression of its own
    arguments, one of CUSTOM_FUNCTIONS.

    A call nested in the arguments as JSON ({"@call": ...}) is its own call:
    it is checked when name_catalogs() reaches it.
    """
    if call["@call"] in CUSTOM_FUNCTIONS:
        return True
    return any(
        f"{name}(" in text
        for text in _own_strings(call.get("args"))
        for name in CUSTOM_FUNCTIONS
    )


def _own_strings(node):
    """Yields the strings in [node] that are not inside a nested call."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _own_strings(item)
    elif isinstance(node, dict) and "@call" not in node:
        for value in node.values():
            yield from _own_strings(value)


def _with_key_after(node: dict, after: str, key: str, value) -> dict:
    """Returns [node] with [key] set to [value], placed right after the key
    [after], where the templates have it."""
    result = {}
    for name, old in node.items():
        if name == key:
            continue
        result[name] = old
        if name == after:
            result[key] = value
    return result
