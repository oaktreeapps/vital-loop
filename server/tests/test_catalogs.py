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

"""Tests for catalogs.py: the two catalog ids, and writing them again on a
screen where Gemini lost them. No LLM calls.

Run from server/:  .venv/bin/python -m unittest -v
"""

import json
import unittest

from agent import build_instruction
from agent import fill_screen
from catalogs import BASIC_CATALOG_ID
from catalogs import CUSTOM_CATALOG_ID
from catalogs import custom_component_types
from catalogs import name_catalogs
from catalogs import template_for_llm
from main import agent_card
from screens import list_flows
from screens import load_screens


class CatalogIdsTest(unittest.TestCase):
    """The ids the server and the app share."""

    def test_the_two_catalogs_have_different_ids(self):
        """The basic catalog is the A2UI v1.0 one; VitalLoop's is its own."""
        self.assertEqual(
            BASIC_CATALOG_ID,
            "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
        )
        self.assertIn("oaktreeapps/vital-loop", CUSTOM_CATALOG_ID)
        self.assertNotEqual(BASIC_CATALOG_ID, CUSTOM_CATALOG_ID)

    def test_the_agent_card_lists_both(self):
        """An A2A client reads which catalogs the agent builds screens from."""
        card = agent_card("pain", "http://localhost:10002")
        extension = card.capabilities.extensions[0]
        self.assertEqual(
            extension.params["supportedCatalogIds"],
            [BASIC_CATALOG_ID, CUSTOM_CATALOG_ID],
        )

    def test_the_custom_components_are_read_from_the_templates(self):
        """Every component the templates mark is known, and no basic one."""
        self.assertEqual(
            custom_component_types(),
            {
                "BloodPressureInput",
                "BloodSugarInput",
                "BodyMapPicker",
                "CareList",
                "CareMap",
                "HeartRateInput",
                "IconBadge",
                "PdfReport",
                "SeverityInput",
                "TemperatureInput",
            },
        )


class NameCatalogsTest(unittest.TestCase):
    """name_catalogs() writes the ids Gemini shortened or dropped."""

    def test_a_custom_component_gets_its_catalog(self):
        """Whether Gemini dropped the "@catalogId" or shortened it."""
        dropped = {"id": "bp", "component": "BloodPressureInput"}
        shortened = {
            "id": "badge",
            "component": "IconBadge",
            "@catalogId": "https://github.com/v1_0/catalog.json",
            "name": "sun",
        }
        self.assertEqual(
            name_catalogs([dropped, shortened]),
            [
                {
                    "id": "bp",
                    "component": "BloodPressureInput",
                    "@catalogId": CUSTOM_CATALOG_ID,
                },
                {
                    "id": "badge",
                    "component": "IconBadge",
                    "@catalogId": CUSTOM_CATALOG_ID,
                    "name": "sun",
                },
            ],
        )
        # The reply itself is not changed.
        self.assertNotIn("@catalogId", dropped)

    def test_a_basic_component_names_no_catalog(self):
        """It comes from the catalog the surface was created with."""
        text = {"id": "title", "component": "Text", "text": "## Hello"}
        self.assertEqual(name_catalogs(text), text)

    def test_a_call_that_uses_count_gets_the_catalog(self):
        """Also when count is inside a ${...} expression of the call."""
        direct = {"@call": "count", "args": {"value": {"@path": "/notes"}}}
        in_expression = {
            "@call": "formatString",
            "args": {"value": "${count(value:${/notes})} / 280"},
        }
        self.assertEqual(
            name_catalogs(direct)["catalogId"], CUSTOM_CATALOG_ID
        )
        self.assertEqual(
            name_catalogs(in_expression)["catalogId"], CUSTOM_CATALOG_ID
        )

    def test_a_call_without_count_names_no_catalog(self):
        """A basic function runs in the basic catalog; a call nested as
        JSON is its own call."""
        plain = {
            "@call": "formatString",
            "args": {"value": "Step ${/step} of 3"},
        }
        self.assertEqual(name_catalogs(plain), plain)

        outer = {
            "@call": "pluralize",
            "args": {
                "value": {"@call": "count", "args": {"value": "abc"}},
                "zero": "None",
                "other": "Some",
            },
        }
        named = name_catalogs(outer)
        self.assertNotIn("catalogId", named)
        self.assertEqual(
            named["args"]["value"]["catalogId"], CUSTOM_CATALOG_ID
        )

    def test_fill_screen_names_the_catalogs(self):
        """Every screen goes through fill_screen() before the app gets it."""
        screen = [
            {
                "version": "1.0",
                "updateComponents": {
                    "surfaceId": "s",
                    "components": [
                        {"id": "root", "component": "SeverityInput"},
                    ],
                },
            }
        ]
        component = fill_screen(screen)[0]["updateComponents"]["components"][0]
        self.assertEqual(component["@catalogId"], CUSTOM_CATALOG_ID)


class TemplateForLlmTest(unittest.TestCase):
    """Gemini reads the templates without the ids the server writes."""

    def test_gemini_never_reads_the_apps_catalog_id(self):
        """So it can't shorten it, and a screen takes no longer to write."""
        for flow in list_flows():
            self.assertNotIn(CUSTOM_CATALOG_ID, build_instruction(flow), flow)
            # It still reads which catalog a screen is created with.
            self.assertIn(BASIC_CATALOG_ID, build_instruction(flow), flow)

    def test_the_server_writes_back_exactly_what_was_taken_out(self):
        """For every screen: a reply that copies what Gemini read becomes
        the template again, id for id."""
        screens = 0
        for flow in list_flows():
            for route, screen in load_screens(flow).items():
                read_by_gemini = template_for_llm(screen)
                self.assertEqual(
                    name_catalogs(json.loads(read_by_gemini)),
                    json.loads(screen),
                    f"{flow} → {route}",
                )
                screens += 1
        self.assertGreater(screens, 15)

    def test_only_whole_lines_are_taken_out(self):
        """The rest of the template text stays as it is, line for line."""
        screen = load_screens("vitals")["start"]
        kept = template_for_llm(screen).split("\n")
        removed = [line for line in screen.split("\n") if line not in kept]
        self.assertTrue(removed)
        for line in removed:
            self.assertIn(CUSTOM_CATALOG_ID, line)


if __name__ == "__main__":
    unittest.main()
