"""D-088: models may give INFERRED suggestions from indirect, case-specific signals. Run: python -m tests.test_inferred_guidance
Offline: prompt text and version only; the existing D-038 tests keep proving that an INFERRED value is never final,
never bulk-confirmed as agreement and never feeds derived fields."""
from __future__ import annotations

import tests.test_model_rows as base

check, PASS, FAIL = base.check, base.PASS, base.FAIL


def main():
    from app import coding
    p = coding.SYSTEM_PROMPT
    check("1 indirect, case-specific signals → INFERRED preferred over INSUFFICIENT",
          "Prefer INFERRED over INSUFFICIENT in that case" in p and "about THIS incident" in p)
    check("2 the signal is quoted and the inference named in the rationale", "quote" in p and '"Inferred:' in p)
    check("3 never from silence, other incidents, general policy, or for dates/counts/names/identifiers",
          "Do NOT infer from silence" in p and "dates, counts, names and identifiers" in p)
    check("4 the researcher reviews every INFERRED value", "a researcher reviews every INFERRED value" in p)
    check("5 the blank default and -9 rules are still there", "Blank is the default" in p and "-9" in p)
    check("6 new analysis version", coding.PROMPT_VERSION in ("wfd-prompt-2026-12-07", "wfd-prompt-2026-12-10"))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
