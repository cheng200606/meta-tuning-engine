"""Forward a turn-based Retail model request to the experiment's metered worker."""

import json
from subprocess import PIPE, Popen, TimeoutExpired

from tau2.data_model.message import AssistantMessage, ToolCall
from tau2.utils.llm_utils import to_litellm_messages


class MeteredRequestStatusError(RuntimeError):
    def __init__(self, attempt_id, status):
        super().__init__(f"Retail metered request {attempt_id}: {status}")
        self.status = status


class MeteredRetailClient:
    def __init__(self, command, episode_id):
        self.command = command
        self.episode_id = episode_id
        self.ordinal = 0

    def __enter__(self):
        self.worker = Popen(self.command, stdin=PIPE, stdout=PIPE, text=True, encoding="utf-8")
        return self

    def __exit__(self, error_type, _value, _traceback):
        self.worker.stdin.close()
        try:
            status = self.worker.wait(timeout=5)
        except TimeoutExpired:
            self.worker.kill()
            self.worker.wait()
            raise
        finally:
            self.worker.stdout.close()
        if status != 0 and error_type is None:
            raise RuntimeError(f"Retail metered worker exited with status {status}")

    def complete(self, kind, model, messages, tools=(), **parameters):
        self.ordinal += 1
        attempt_id = f"{self.episode_id}:{self.ordinal}"
        payload = {
            "id": attempt_id, "kind": kind, "model": model, "parameters": parameters,
            "messages": to_litellm_messages(list(messages)),
            "tools": [tool.openai_schema for tool in tools],
        }
        response = self.exchange(payload)["value"]
        choices = response.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or choices[0]["message"]["role"] != "assistant":
            raise ValueError("Expected exactly one assistant choice")
        choice = choices[0]["message"]
        calls = [
            ToolCall(id=call["id"], name=call["function"]["name"],
                     arguments=json.loads(call["function"]["arguments"]), requestor="assistant")
            for call in choice.get("tool_calls") or ()
        ]
        return AssistantMessage(
            role="assistant", content=choice.get("content"), tool_calls=calls or None,
            usage=response.get("usage"),
        )

    def exchange(self, payload):
        attempt_id = payload["id"]
        self.worker.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.worker.stdin.flush()
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError(f"Retail metered worker stopped during {attempt_id}")
        result = json.loads(line)
        if result.get("id") != attempt_id:
            raise MeteredRequestStatusError(attempt_id, "mismatched_attempt_id")
        if result.get("status") != "completed":
            raise MeteredRequestStatusError(attempt_id, result.get("status", "invalid_response"))
        return result

    def reserve_luna(self, call_number, role, retry_of=None):
        kinds = {"user_simulator": "luna_user_simulator", "language_judge": "luna_initial_judge"}
        attempt = f"{self.episode_id}:luna:{call_number}"
        self.exchange({"id": attempt, "kind": kinds[role], "operation": "reserve_luna", "retryOf": retry_of})
        return attempt

    def settle_luna(self, attempt, agent_id):
        self.exchange({"id": attempt, "operation": "settle_luna", "agentId": agent_id})

    def generate_agent(self, *, model, tools, messages, call_name, **parameters):
        if call_name != "agent_response":
            raise ValueError(f"Unexpected Agent call name: {call_name}")
        return self.complete("agent", model, messages, tools, **parameters)
