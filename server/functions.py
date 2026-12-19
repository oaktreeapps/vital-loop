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

"""The functions the app can call on the server without asking Gemini.

A2UI v1.0 lets an app ask its agent for one small answer, instead of a whole
new screen, with a callAgentFunction message:

  {"version": "1.0", "callAgentFunction": {
     "surfaceId": "summary", "functionCallId": "call_1",
     "callFunction": {"@call": "checkCity", "args": {"city": "Sacramento"}}}}

agent_executor.py hands such a message to answer_call(), which runs the
function from AGENT_FUNCTIONS and builds the answer:

  {"version": "1.0", "agentFunctionResponse": {
     "functionCallId": "call_1", "value": {"found": true}}}

or, when there is no answer, an "error" with a code and a message in place of
the "value". In the app, the calls are made by lib/services/genui_session.dart.
"""

import logging

from catalogs import CUSTOM_CATALOG_ID
from places import check_city
from streaming import A2UI_VERSION

logger = logging.getLogger(__name__)  # Logs calls, never their arguments.

# The error codes A2UI v1.0 defines for a call that has no answer.
UNKNOWN_FUNCTION = "UNKNOWN_FUNCTION"
INVALID_FUNCTION_CALL = "INVALID_FUNCTION_CALL"
EXECUTION_ERROR = "EXECUTION_ERROR"


async def _check_city(args: dict) -> dict:
    """The function "checkCity": whether the care search knows args["city"].

    Raises:
        ValueError: args has no city.
        places.PlacesError: the city couldn't be looked up right now.
    """
    city = args.get("city")
    if not isinstance(city, str) or not city.strip():
        raise ValueError('checkCity needs a "city".')
    return await check_city(city)


# Every function the app may call, by the name it calls it with.
AGENT_FUNCTIONS = {"checkCity": _check_city}


async def answer_call(call) -> dict:
    """Runs the function [call] names and returns the message that answers it.

    Args:
        call: the body of a callAgentFunction message.

    Never raises: a call that can't be answered gets an error response, so
    the app doesn't wait for nothing.
    """
    if not isinstance(call, dict):
        call = {}
    call_id = call.get("functionCallId")
    function = call.get("callFunction")
    if not isinstance(function, dict):
        function = {}
    name = function.get("@call")
    args = function.get("args") or {}
    catalog_id = function.get("catalogId", CUSTOM_CATALOG_ID)

    run = AGENT_FUNCTIONS.get(name) if isinstance(name, str) else None
    if run is None or catalog_id != CUSTOM_CATALOG_ID:
        return _error(call_id, UNKNOWN_FUNCTION, f"No function {name!r}.")
    try:
        if not isinstance(args, dict):
            raise ValueError(f"{name} needs its arguments as an object.")
        value = await run(args)
    except ValueError as error:
        return _error(call_id, INVALID_FUNCTION_CALL, str(error))
    except Exception as error:  # pylint: disable=broad-exception-caught
        logger.warning("%s failed: %s", name, error)
        return _error(call_id, EXECUTION_ERROR, str(error))
    return _response(call_id, {"value": value})


def _error(call_id, code: str, message: str) -> dict:
    """Returns the response that says why there is no answer."""
    return _response(call_id, {"error": {"code": code, "message": message}})


def _response(call_id, result: dict) -> dict:
    """Wraps [result] as the agentFunctionResponse to the call [call_id]."""
    return {
        "version": A2UI_VERSION,
        "agentFunctionResponse": {"functionCallId": call_id, **result},
    }
