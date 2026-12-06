"""The six candidate Agent configurations for turn-based Retail."""

from collections.abc import Callable

from tau2.agent.base_agent import ValidAgentInputMessage
from tau2.agent.llm_agent import AGENT_INSTRUCTION, SYSTEM_PROMPT, LLMAgent, LLMAgentState
from tau2.data_model.message import AssistantMessage, MultiToolMessage, UserMessage


PROMPT_STYLES = {
    "concise": "Use tools when needed and answer directly with minimal explanation.",
    "step_by_step": "Decompose the task into steps, execute them with the provided tools, then give the final answer.",
    "constrained": "Follow the task exactly, use only the provided tools, verify each tool result before proceeding, and output only what the task asks for.",
}
TOOL_LIMITS = (1, 3)
RETAIL_CONFIGS = tuple((style, limit) for style in PROMPT_STYLES for limit in TOOL_LIMITS)
RETAIL_INSTRUCTION = AGENT_INSTRUCTION.replace(
    "- Make a tool call.", "- Request one or more tool calls.",
)


class RetailAgent(LLMAgent[LLMAgentState]):
    def __init__(
        self, *, tools, domain_policy, llm, llm_args, prompt_style: str,
        tool_limit: int, generate_agent: Callable[..., AssistantMessage], text_first_turn: bool = False,
    ):
        if (prompt_style, tool_limit) not in RETAIL_CONFIGS:
            raise ValueError(f"Unsupported Retail configuration: {prompt_style}/{tool_limit}")
        super().__init__(tools=tools, domain_policy=domain_policy, llm=llm, llm_args=llm_args)
        self.prompt_style = prompt_style
        self.tool_limit = tool_limit
        self.generate_agent = generate_agent
        self.text_first_turn = text_first_turn
        self.tool_turns: list[tuple[int, int]] = []

    @property
    def system_prompt(self) -> str:
        instruction = f"{RETAIL_INSTRUCTION}\n\n{PROMPT_STYLES[self.prompt_style]}"
        return SYSTEM_PROMPT.format(agent_instruction=instruction, domain_policy=self.domain_policy)

    def _generate_next_message(
        self, message: ValidAgentInputMessage, state: LLMAgentState,
    ) -> AssistantMessage:
        if isinstance(message, UserMessage) and message.is_audio:
            raise ValueError("RetailAgent expects turn-based text messages")
        hide_tools = self.text_first_turn and isinstance(message, UserMessage) and not any(
            isinstance(prior, UserMessage) for prior in state.messages
        )
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        response = self.generate_agent(
            model=self.llm, tools=[] if hide_tools else self.tools, messages=state.system_messages + state.messages,
            call_name="agent_response", **self.llm_args,
        )
        calls = response.tool_calls or []
        if hide_tools and calls:
            raise ValueError("Retail model returned tool calls on a text-only opening")
        if not calls:
            return response
        admitted_calls = calls[:self.tool_limit]
        self.tool_turns.append((len(calls), len(admitted_calls)))
        if len(admitted_calls) == len(calls):
            return response
        # Persist only the admitted calls in model-visible history. Future replies
        # decide what to do after those actual results reach the model.
        return response.model_copy(update={"tool_calls": admitted_calls})
