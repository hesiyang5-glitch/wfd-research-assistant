"""D-108: Claude gets a thinking reserve on top of its visible-output allowance. Run:
    python -m tests.test_claude_thinking_reserve
Case #85 batch 12 (5 variables): 4,274 of 7,500 output tokens were thinking and the reply was cut off."""
from __future__ import annotations

import tests.test_model_rows as base

check, PASS, FAIL = base.check, base.PASS, base.FAIL


def main():
    from app import coding
    s = {**coding.DEFAULT_SETTINGS}
    claude, gpt = coding._Spec("anthropic", "claude-sonnet-5-5"), coding._Spec("openai", "gpt-5.5")
    five = coding.provider_max_tokens(claude, 5, s)
    check("1 Claude, 5 variables: 7,500 visible allowance + 5,000 thinking reserve", five == 12500, five)
    check("2 the #85 reply (4,274 thinking + ~3,226 visible, cut off at 7,500) now fits with room", five - 4274 > 7500 - 4274 + 3000)
    check("3 Claude is capped (12 variables)", coding.provider_max_tokens(claude, 12, s) == min(coding.CLAUDE_MAX_OUTPUT_TOKENS, 5000 + coding.batch_max_tokens(12)))
    check("4 OpenAI allowance unchanged", coding.provider_max_tokens(gpt, 5, s) == min(32000, 16000 + 1500 + 1200 * 5))
    w = coding.one_request_worst_cost("anthropic", s)
    check("5 worst-case cost of one Claude request includes the reserve", w and w >= coding.cost_usd("claude-sonnet-5-5", 1, five) - 0.001, w)
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
