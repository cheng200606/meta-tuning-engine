"""Compose the pinned Retail DB check with validated language-judge evidence."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import json
from typing import Literal

from tau2.data_model.message import Message
from tau2.data_model.tasks import RewardType, Task
from tau2.domains.retail.environment import get_environment
from tau2.evaluator.evaluator_env import EnvironmentEvaluator


LanguageJudge = Callable[[tuple[str, ...], Sequence[Message]], str]


class InsufficientLanguageEvidence(ValueError):
    pass


@dataclass(frozen=True)
class RetailScore:
    db_success: bool
    success: bool | None
    language_status: Literal[
        "not_required", "skipped_db_failure", "scored", "invalid_response", "insufficient_evidence"
    ]
    assertion_scores: tuple[bool, ...] = ()
    error: str | None = None


def validate_assertions(expected: tuple[str, ...], response: str) -> tuple[bool, ...]:
    payload = json.loads(response)
    if payload == {"status": "insufficient_evidence"}:
        raise InsufficientLanguageEvidence("Language judge abstained")
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("language judge must return a results array")
    by_assertion = {}
    for result in payload["results"]:
        if not isinstance(result, dict):
            raise ValueError("language judge result must be an object")
        name = result.get("expectedOutcome")
        met = result.get("metExpectation")
        if not isinstance(name, str) or name not in expected or name in by_assertion:
            raise ValueError("language judge returned an unknown or duplicate assertion")
        if type(met) is not bool:
            raise ValueError("language judge result must contain a Boolean verdict")
        by_assertion[name] = met
    if len(by_assertion) != len(expected):
        raise ValueError("language judge omitted an expected assertion")
    return tuple(by_assertion[name] for name in expected)


def score_retail_trajectory(
    task: Task,
    trajectory: Sequence[Message],
    judge: LanguageJudge,
) -> RetailScore:
    """Caller supplies the judge so all paid requests can pass through its ledger."""
    criteria = task.evaluation_criteria
    if criteria is None or set(criteria.reward_basis) not in (
        {RewardType.DB}, {RewardType.DB, RewardType.NL_ASSERTION}
    ):
        raise ValueError("unsupported Retail reward basis")
    expected = tuple(criteria.nl_assertions or ()) if RewardType.NL_ASSERTION in criteria.reward_basis else ()
    if len(expected) != len(set(expected)):
        raise ValueError("Retail task contains duplicate language assertions")
    env_result = EnvironmentEvaluator.calculate_reward(get_environment, task, list(trajectory))
    if env_result.db_check is None or env_result.db_check.db_reward not in (0, 1):
        raise ValueError("Retail database evaluation did not return a binary result")
    db_success = env_result.db_check.db_reward == 1
    if not expected:
        return RetailScore(db_success, db_success, "not_required")
    if not db_success:
        return RetailScore(False, False, "skipped_db_failure")
    response = judge(expected, trajectory)
    try:
        scores = validate_assertions(expected, response)
    except InsufficientLanguageEvidence:
        return RetailScore(True, None, "insufficient_evidence")
    except (TypeError, ValueError) as error:
        return RetailScore(True, None, "invalid_response", error=str(error))
    return RetailScore(True, all(scores), "scored", scores)
