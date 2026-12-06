"""D-087: when message-characteristic variables are evidence gaps, the follow-up round searches for the alert text itself
instead of one query per message variable. Run:  python -m tests.test_alert_text_search   (offline, no search sent)"""
from __future__ import annotations

import tests.test_model_rows as base  # same offline setup (temp data dir, network guard)

check, PASS, FAIL = base.check, base.PASS, base.FAIL


def main():
    from app import research
    g = lambda *n: [{"name": x, "strength": 0.1} for x in n]
    msg = ["MESSAGE_CHARACTERISTICS_LANGUAGE", "MESSAGE_CHARACTERISTICS_EMOTIONAL_TONE",
           "MESSAGE_CHARACTERISTICS_LENGTH (Char. No Space)"]
    out = research.gap_queries(None, g(*msg, "ALERT_APPROVAL_PROCESS", "EQUITY_IMPACT"))
    texts = [q for _, q, _ in out]
    check("1 the alert-text queries come first and target all message gaps",
          texts[:2] == list(research.ALERT_TEXT_QUERIES) and out[0][2] == msg and out[1][2] == msg, out[:2])
    check("2 no separate per-message-variable queries", not any(p.startswith("gap: MESSAGE_CHARACTERISTICS") for p, _, _ in out))
    check("3 other gaps keep their own queries", {p for p, _, _ in out[2:]} == {"gap: ALERT_APPROVAL_PROCESS", "gap: EQUITY_IMPACT"})
    before = len(g(*msg, "ALERT_APPROVAL_PROCESS", "EQUITY_IMPACT"))
    check("4 never more paid searches than one per gap variable", len(out) <= before, (len(out), before))
    plain = research.gap_queries(None, g("ALERT_APPROVAL_PROCESS", "EQUITY_IMPACT"))
    check("5 without message gaps nothing changes", [p for p, _, _ in plain] == ["gap: ALERT_APPROVAL_PROCESS",
                                                                                  "gap: EQUITY_IMPACT"])
    check("6 the per-round limit still holds", len(research.gap_queries(None, g(*msg, *[f"X_{i}" for i in range(20)]),
                                                                          limit=8)) <= 8)
    check("7 the queries use the case's core terms placeholder", all("{core}" in q for q in research.ALERT_TEXT_QUERIES))
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
