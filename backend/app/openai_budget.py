"""Lifetime budget for this workbench's GPT-6.2 Sol text requests."""
from dataclasses import dataclass

from sqlalchemy import update
from sqlalchemy.engine import Engine

from .models import ModelBudget
from .security import token_digest

MODEL = "gpt-6.2-sol"
MAX_OUTPUT_TOKENS = 16_384


class BudgetError(RuntimeError):
    pass


def cost_microusd(prompt, completion, cached=0, ordinary=0, short_writes=0):
    # Standard USD per million tokens, also micro-USD per token. Unknown
    # input is charged at the most expensive (12-hour cache write) rate.
    # https://developers.openai.com/api/docs/models/gpt-6.2-sol
    long_context = prompt > 272_000
    other = prompt - cached - ordinary - short_writes
    input_tenths = cached + ordinary * 20 + short_writes * 25 + other * 50
    input_cost = (input_tenths * (2 if long_context else 1) + 9) // 10
    return input_cost + completion * (15 if long_context else 10)


def _usage_tokens(usage):
    if not isinstance(usage, dict):
        return None
    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if type(prompt) is not int or prompt <= 0 or type(completion) is not int or completion < 0:
        return None
    return prompt, completion


def _cache_breakdown(usage, prompt):
    details = usage.get("prompt_tokens_details") or {}
    if not isinstance(details, dict):
        return None
    cached = details.get("cached_tokens", 0)
    if type(cached) is not int or not 0 <= cached <= prompt:
        return None
    # Older usage schemas do not report writes separately.
    writes = details.get("cache_write_tokens", prompt - cached)
    lifetimes = details.get("cache_write_tokens_details") or {}
    if not isinstance(lifetimes, dict) or type(writes) is not int or not 0 <= writes <= prompt - cached:
        return None
    short_writes = lifetimes.get("ttl_30m_tokens", 0)
    if type(short_writes) is not int or not 0 <= short_writes <= writes:
        return None
    return cached, prompt - cached - writes, short_writes


def reported_cost(payload):
    if not isinstance(payload, dict) or payload.get("service_tier", "default") != "default":
        return None
    usage = payload.get("usage")
    tokens = _usage_tokens(usage)
    if tokens is None:
        return None
    prompt, completion = tokens
    breakdown = _cache_breakdown(usage, prompt)
    if breakdown is None:
        return None
    cached, ordinary, short_writes = breakdown
    return cost_microusd(prompt, completion, cached, ordinary, short_writes)


@dataclass(frozen=True)
class Budget:
    engine: Engine
    key_digest: str
    limit_microusd: int

    @classmethod
    def for_key(cls, db, key):
        row = db.get(ModelBudget, token_digest(key)) if key else None
        return cls(db.get_bind(), row.key_digest, row.limit_microusd) if row else None

    def reserve(self, system_prompt, user_prompt):
        # Two text-only messages. UTF-8 bytes bound byte-level tokens; allow
        # extra room for message framing and cap at the model's input limit.
        prompt_bound = min(922_000, len(system_prompt.encode()) + len(user_prompt.encode()) + 2048)
        reserved = cost_microusd(prompt_bound, MAX_OUTPUT_TOKENS)
        used = ModelBudget.used_microusd
        with self.engine.begin() as conn:
            result = conn.execute(update(ModelBudget).where(
                ModelBudget.key_digest == self.key_digest, used + reserved <= ModelBudget.limit_microusd,
            ).values(used_microusd=used + reserved))
            if result.rowcount != 1:
                raise BudgetError(f"本工作台的 OpenAI 累计额度为 ${self.limit_microusd / 1_000_000:g}，余额不足以覆盖此次请求。")
        return reserved

    def settle(self, reserved, response):
        # Keep the reservation across crashes, timeouts, and unknown outcomes.
        if response.status_code in (400, 401, 403, 404, 413, 422, 429):
            cost = 0
        elif response.is_success:
            try:
                cost = reported_cost(response.json())
            except ValueError:
                return
        else:
            return
        if cost is not None and cost != reserved:
            with self.engine.begin() as conn:
                conn.execute(update(ModelBudget).where(ModelBudget.key_digest == self.key_digest).values(
                    used_microusd=ModelBudget.used_microusd + (cost - reserved),
                ))
