"""A stand-in for the Anthropic client that plays back scripted tool calls."""

import copy
import json
from types import SimpleNamespace

from anthropic.types import Message


def turn(*calls, stop_reason=None, usage=None):
    """One model reply. Each call is (tool name, arguments)."""
    content = [
        {"type": "tool_use", "id": f"t{number}", "name": name, "input": arguments}
        for number, (name, arguments) in enumerate(calls)
    ]
    return Message.model_validate(
        {
            "id": "m",
            "type": "message",
            "role": "assistant",
            "model": "fake",
            "content": content,
            "stop_reason": stop_reason or ("tool_use" if calls else "end_turn"),
            "usage": usage or {"input_tokens": 100, "output_tokens": 100},
        }
    )


def reply(answer, stop_reason="end_turn"):
    """One model reply that holds a JSON answer."""
    message = turn(stop_reason=stop_reason).model_dump()
    message["content"] = [{"type": "text", "text": json.dumps(answer)}]
    return Message.model_validate(message)


class FakeClient:
    def __init__(self, turns, input_tokens=1_000):
        self.turns = list(turns)
        self.requests = []
        self.messages = self
        self.input_tokens = input_tokens

    def count_tokens(self, **request):
        return SimpleNamespace(input_tokens=self.input_tokens)

    def create(self, **request):
        self.requests.append(copy.deepcopy(request))
        return self.turns.pop(0)

    def last_results(self):
        """The tool results in the newest request, as (is_error, text)."""
        results = self.requests[-1]["messages"][-1]["content"]
        return [(result.get("is_error", False), result["content"]) for result in results]
