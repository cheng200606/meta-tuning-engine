import os
import sys
import unittest

os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
os.environ["LITELLM_TELEMETRY"] = "False"

def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError(f"Network access during offline Retail check: {event}")


if __name__ == "__main__":
    sys.addaudithook(deny_network)

from loguru import logger
from tau2.data_model.message import AssistantMessage, ToolCall, ToolMessage, UserMessage
from tau2.domains.retail.environment import get_environment, get_tasks
from tau2.orchestrator.orchestrator import Orchestrator
from tau2.user.user_simulator import DummyUser
from tau2.user.user_simulator_base import STOP

from retail_agent import RETAIL_CONFIGS, RetailAgent


class ScriptedUser(DummyUser):
    def generate_next_message(self, message, state):
        content = "Please check my orders." if not state.messages else STOP
        reply = UserMessage.text(content)
        state.messages.extend([message, reply])
        return reply, state


class RetailAgentTests(unittest.TestCase):
    def test_six_distinct_configurations_keep_the_retail_policy(self):
        self.assertEqual(len(set(RETAIL_CONFIGS)), 6)
        prompts = {}
        for style, limit in RETAIL_CONFIGS:
            agent = RetailAgent(
                tools=[], domain_policy="RETAIL_POLICY", llm="fixture", llm_args={},
                prompt_style=style, tool_limit=limit, generate_agent=lambda **_: None,
            )
            self.assertIn("<policy>\nRETAIL_POLICY\n</policy>", agent.system_prompt)
            self.assertIn("Request one or more tool calls.", agent.system_prompt)
            prompts[style, limit] = agent.system_prompt
        for style in {style for style, _ in RETAIL_CONFIGS}:
            self.assertEqual(prompts[style, 1], prompts[style, 3])
        self.assertEqual(len(set(prompts.values())), 3)

    def test_text_first_turn_restores_tools_after_first_customer_message(self):
        for style, limit in RETAIL_CONFIGS:
            with self.subTest(style=style, limit=limit):
                calls = []
                env = get_environment()

                def generate_agent(**request):
                    calls.append(request["tools"])
                    return AssistantMessage.text("What is your name and ZIP code?")

                agent = RetailAgent(
                    tools=env.get_tools(), domain_policy=env.get_policy(), llm="fixture",
                    llm_args={}, prompt_style=style, tool_limit=limit,
                    generate_agent=generate_agent, text_first_turn=True,
                )
                state = agent.get_init_state([AssistantMessage.text("How may I help?")])
                _, state = agent.generate_next_message(UserMessage.text("Check my orders."), state)
                agent.generate_next_message(UserMessage.text("Pat Lee, ZIP 12345."), state)
                self.assertEqual(calls, [[], agent.tools])
                self.assertTrue(agent.tools)

    def test_tau2_routes_only_admitted_calls_and_returns_their_results(self):
        logger.remove()
        task = next(task for task in get_tasks("train") if task.id == "34")
        reads = [action for action in task.evaluation_criteria.actions if action.name == "get_order_details"]
        self.assertEqual(len(reads), 3)
        calls = [
            ToolCall(id=f"fixture-{index}", name=action.name, arguments=action.arguments, requestor="assistant")
            for index, action in enumerate([*reads, reads[0]])
        ]
        response = AssistantMessage(role="assistant", tool_calls=calls)

        for limit in (1, 3):
            with self.subTest(limit=limit):
                requests = []

                def generate_agent(**kwargs):
                    requests.append(kwargs)
                    if len(requests) == 1:
                        return response
                    return AssistantMessage.text("I checked the orders.")

                env = get_environment()
                agent = RetailAgent(
                    tools=env.get_tools(), domain_policy=env.get_policy(), llm="fixture",
                    llm_args={"temperature": 0}, prompt_style="concise",
                    tool_limit=limit, generate_agent=generate_agent,
                )
                result = Orchestrator(
                    domain="retail", agent=agent, user=ScriptedUser(), environment=env,
                    task=task, max_steps=12, seed=7,
                ).run()
                self.assertEqual(len(requests), 2)
                self.assertEqual(agent.tool_turns, [(4, limit)])
                ids = [call.id for call in calls[:limit]]
                results = [msg for msg in result.messages if isinstance(msg, ToolMessage)]
                self.assertEqual([msg.id for msg in results], ids)
                self.assertTrue(all(not msg.error for msg in results))
                followup = requests[1]["messages"]
                prior_response = next(
                    msg for msg in followup if isinstance(msg, AssistantMessage) and msg.tool_calls
                )
                self.assertEqual([call.id for call in prior_response.tool_calls], ids)
                self.assertEqual([msg.id for msg in followup if isinstance(msg, ToolMessage)], ids)
                self.assertEqual([call.id for call in response.tool_calls], [call.id for call in calls])
                self.assertEqual(requests[1]["seed"], 7)


if __name__ == "__main__":
    unittest.main()
