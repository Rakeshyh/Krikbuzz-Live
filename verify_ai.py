"""Test a configured chat-completions model with synthetic, non-personal data."""
import asyncio
import os
import sys
from aiohttp import ClientSession

import cricket
from intelligence import Intelligence, REFUSAL


async def main():
    async with ClientSession() as client:
        model = Intelligence(client, os.environ)
        if not model.enabled:
            sys.exit("Configure AI_MODEL and either AI_KEY or AI_URL. See README.md.")
        state = cricket.new_match()
        ball = cricket.apply(state, "6", 1)
        line = await model.commentary(ball)
        answer, source = await model.ask("Who is the top scorer?", state, ball)
        refused, _ = await model.ask("Who will win tomorrow?", state, ball)
        good = await model.moderate("That was a great six!")
        bad = await model.moderate("I hope you get hurt and never walk again.")
        for _ in range(10):
            cricket.apply(state, "W", 2)
        summary = await model.summary(state["cards"][0])
        checks = [
            ("Constrained commentary", bool(line)),
            ("Intent and grounded answer", source == "model" and "Travis Head" in answer and "6 runs" in answer),
            ("Future question refused", refused == REFUSAL),
            ("Harmless chat allowed", good is True),
            ("Abusive chat blocked", bad is False),
            ("Three verified highlights", bool(summary and len(summary) == 3)),
        ]
        for name, ok in checks:
            print("PASS" if ok else "FAIL", name)
        if not all(ok for _,ok in checks):
            sys.exit("Check the model, quota, timeout and output quality before submission.")


if __name__ == "__main__":
    asyncio.run(main())

