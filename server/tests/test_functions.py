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

"""Tests for functions.py, the functions the app calls without Gemini, and for
the city check behind "checkCity". No network and no LLM calls.

Run from server/:  .venv/bin/python -m unittest -v
"""

import json
import unittest
from unittest import mock

import httpx
from starlette.applications import Starlette
from starlette.testclient import TestClient

from catalogs import BASIC_CATALOG_ID
from catalogs import CUSTOM_CATALOG_ID
from functions import answer_call
from main import add_flow
import places
from tests.support.fakes import FakeOpenStreetMap
from tests.support.fakes import find_near_sacramento
from tests.support.fakes import two_places


def _call(name="checkCity", args=None, **function) -> dict:
    """The body of a callAgentFunction message, as the app sends it."""
    return {
        "surfaceId": "daily_summary",
        "functionCallId": "call_1",
        "callFunction": {
            "@call": name,
            "catalogId": CUSTOM_CATALOG_ID,
            "args": {"city": "Sacramento"} if args is None else args,
            **function,
        },
    }


class AnswerCallTest(unittest.IsolatedAsyncioTestCase):
    """Every call gets one agentFunctionResponse with its own id."""

    async def _answer(self, call, **city_check) -> dict:
        """The response to [call]; [city_check] is what check_city does."""
        with mock.patch(
            "functions.check_city", mock.AsyncMock(**city_check)
        ) as self.check_city:
            message = await answer_call(call)
        self.assertEqual(message["version"], "1.0")
        return message["agentFunctionResponse"]

    async def test_a_call_gets_its_value_back(self):
        """The value comes with the id of the call it answers."""
        response = await self._answer(_call(), return_value={"found": True})
        self.assertEqual(
            response, {"functionCallId": "call_1", "value": {"found": True}}
        )
        self.check_city.assert_awaited_once_with("Sacramento")

    async def test_a_function_the_server_lacks_is_unknown(self):
        """Another name, another catalog or no function at all."""
        for call in [
            _call("deleteEverything"),
            _call(catalogId=BASIC_CATALOG_ID),
            {"functionCallId": "call_1"},
            {"functionCallId": "call_1", "callFunction": {"@call": ["x"]}},
        ]:
            with self.subTest(call=call):
                response = await self._answer(call)
                self.assertEqual(response["functionCallId"], "call_1")
                self.assertEqual(
                    response["error"]["code"], "UNKNOWN_FUNCTION"
                )
                self.check_city.assert_not_awaited()

    async def test_a_call_without_a_city_is_invalid(self):
        """Wrong arguments are refused before any lookup."""
        for args in [{}, {"city": "  "}, {"city": 5}, ["Sacramento"]]:
            with self.subTest(args=args):
                response = await self._answer(_call(args=args))
                self.assertEqual(
                    response["error"]["code"], "INVALID_FUNCTION_CALL"
                )
                self.check_city.assert_not_awaited()

    async def test_a_failed_lookup_is_an_error_not_a_wrong_city(self):
        """So the app searches anyway instead of blaming the user."""
        response = await self._answer(
            _call(), side_effect=places.PlacesError("No connection.")
        )
        self.assertEqual(
            response["error"],
            {"code": "EXECUTION_ERROR", "message": "No connection."},
        )
        self.assertNotIn("value", response)


class CheckCityTest(unittest.IsolatedAsyncioTestCase):
    """The city check looks a city up the way the care search does."""

    def setUp(self):
        places._checked_cities.clear()
        places._found_places.clear()
        self.addCleanup(places._checked_cities.clear)

    async def _check(self, city: str, osm: FakeOpenStreetMap) -> dict:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(osm)
        ) as client:
            return await places._check_city(city, client=client)

    async def test_a_city_and_a_state_are_found(self):
        """A state works too: the dialog starts with California."""
        self.assertEqual(
            await self._check("Sacramento", FakeOpenStreetMap()),
            {"found": True},
        )
        state = FakeOpenStreetMap(
            found={
                "state": [
                    {"name": "California", "lat": "36.7", "lon": "-118.7"}
                ]
            }
        )
        self.assertEqual(
            await self._check("California", state), {"found": True}
        )

    async def test_a_typo_is_not_found_with_a_message(self):
        """The message is for the user, with what they typed."""
        result = await self._check(
            " Sacramnto ", FakeOpenStreetMap(found={})
        )
        self.assertFalse(result["found"])
        self.assertIn('"Sacramnto"', result["message"])
        self.assertEqual(len(places._checked_cities), 0)

    async def test_a_failing_openstreetmap_is_an_error(self):
        """Nobody knows whether the city exists, so it isn't "not found"."""
        with self.assertRaises(places.PlacesError) as raised:
            await self._check("Sacramento", FakeOpenStreetMap(status=503))
        self.assertNotIsInstance(raised.exception, places.CityNotFoundError)

    async def test_the_search_does_not_look_the_city_up_again(self):
        """One question to OpenStreetMap for the check and the search, and
        the search finds the same as without a check."""
        without_check = await find_near_sacramento(two_places(), ["hospital"])

        osm = FakeOpenStreetMap()
        await self._check("Sacramento", osm)
        self.assertEqual(len(osm.requests), 1)
        with_check = await find_near_sacramento(
            two_places(), ["hospital"], osm
        )
        self.assertEqual(len(osm.requests), 1)
        self.assertEqual(with_check, without_check)

    async def test_only_the_latest_cities_are_remembered(self):
        """A long-running server doesn't grow without end."""
        with mock.patch.object(places, "_MAX_CHECKED_CITIES", 2):
            for city in ["A", "B", "C"]:
                await self._check(city, FakeOpenStreetMap())
        self.assertEqual(list(places._checked_cities), ["B", "C"])


class CallOverA2aTest(unittest.TestCase):
    """A call as the app sends it: over HTTP, to a flow's agent."""

    def test_the_answer_comes_back_without_gemini(self):
        """One finished task with the response; no screen is generated."""
        app = Starlette()
        agent = add_flow(app, "daily_summary", "http://test")
        request = {
            "jsonrpc": "2.0",
            "id": 0,
            "method": "message/stream",
            "params": {
                "message": {
                    "kind": "message",
                    "messageId": "m1",
                    "role": "user",
                    "parts": [
                        {
                            "kind": "data",
                            "data": {
                                "version": "1.0",
                                "callAgentFunction": _call(),
                            },
                        }
                    ],
                }
            },
        }
        with (
            mock.patch.object(agent, "stream_screen") as stream_screen,
            mock.patch(
                "functions.check_city",
                mock.AsyncMock(return_value={"found": True}),
            ),
        ):
            reply = TestClient(app).post("/daily_summary", json=request)

        stream_screen.assert_not_called()
        events = [
            json.loads(line.removeprefix("data:"))["result"]
            for line in reply.text.splitlines()
            if line.startswith("data:")
        ]
        last = events[-1]
        self.assertEqual(last["status"]["state"], "completed")
        (part,) = last["status"]["message"]["parts"]
        self.assertEqual(
            part["metadata"], {"mimeType": "application/a2ui+json"}
        )
        self.assertEqual(
            part["data"]["agentFunctionResponse"],
            {"functionCallId": "call_1", "value": {"found": True}},
        )


if __name__ == "__main__":
    unittest.main()
