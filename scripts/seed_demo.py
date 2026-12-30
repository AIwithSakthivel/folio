"""Fill a Folio database with sample entries so you can try the UI.

    FOLIO_DATA_DIR=./demo-data python scripts/seed_demo.py
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

from folio.db import Store

D = date.today()
ago = lambda n: (D - timedelta(days=n)).isoformat()  # noqa: E731

ENTRIES = [
    dict(title="November release retro", category="work", note_date=ago(3), pinned=True, tags=["release", "nl2sql"],
         body="## Context\nShipped the November release of the NL2SQL service to two customer teams.\n\n"
              "## Wins\n- Cut p95 latency from 4.1s to 1.7s by caching schema embeddings\n- Zero rollback; clean handoff to support\n\n"
              "## Impact\n- Query accuracy on the customer eval set went from 71% to 84%\n\n"
              "## Lessons learned\n- Freeze the eval set *before* the last sprint — we moved the goalposts twice\n- Pair with the customer's DBA earlier; schema quirks cost us a week\n\n"
              "## Next\n- Write up the caching design for the team wiki\n- Ask for the customer's feedback on accuracy by Dec 20",
         actions=[("Write up the schema-cache design for the wiki", None, True), ("Collect customer feedback on accuracy", ago(-12), False)]),
    dict(title="Quarter-end follow-ups", category="work", note_date=ago(2), tags=["planning"],
         body="Loose ends to close before the quarter does.",
         actions=[("Send the capacity estimate", ago(3), False), ("Review the onboarding notebook", D.isoformat(), False),
                  ("Draft the Q1 eval plan", (D + timedelta(days=6 - D.weekday())).isoformat(), False), ("Plan the team offsite", ago(-25), False)]),
    dict(title="Week 49 reflection", category="reflection", note_date=ago(1), tags=["weekly"],
         body="## Done\n- Release retro, eval dashboard v2\n\n## Went well\n- Mornings blocked for deep work actually worked\n\n## Could be better\n- Too many context switches on Thursday\n\n## Next week\n- Draft the benchmark section of the paper"),
    dict(title="Learned: schema linking beats bigger prompts", category="learning", note_date=ago(6), tags=["research", "nl2sql"],
         body="## What I learned\nPruning the schema to the top-k relevant tables before generation helped more than adding few-shot examples.\n\n"
              "> Context is a budget, not a bucket.\n\n## Where I'll use it\n- The NL2API tool-selection step"),
    dict(title="Mentored two new joiners on eval hygiene", category="work", note_date=ago(10), tags=["mentoring"],
         body="Walked them through train/test leakage, frozen eval sets and reporting confidence intervals.\n\n## Feedback received\n- \"Clearest explanation of leakage I've had\" — keep the notebook as a template"),
    dict(title="Thought: write the blog before the code", category="thoughts", note_date=ago(15), tags=["writing"],
         body="Writing the README first forces me to decide what the thing *is*. Try it for the next side project."),
    dict(title="Benchmark: agent tool-calling across 4 models", category="work", note_date=ago(24), tags=["benchmark", "agents"],
         body="## Context\nCompared tool-call accuracy and latency on 300 dialogs.\n\n## Wins\n- Reproducible harness, results in one table\n\n## Lessons learned\n- Report variance across 3 seeds; single runs lied to us twice",
         actions=[("Publish the harness on GitHub", None, False), ("Thread on X with the headline chart", None, False)]),
    dict(title="Long weekend home", category="personal", note_date=ago(33), tags=["family"],
         body="Slow mornings, coconut groves, no laptop. Came back with a clearer head."),
    dict(title="October planning with the product lead", category="work", note_date=ago(48), tags=["planning"],
         body="## Agreed\n- Accuracy over breadth for Q4\n- One new capability, not three\n\n## Open questions\n- Who owns the eval set long term?"),
    dict(title="Paper accepted at workshop", category="work", note_date=ago(70), pinned=True, tags=["research", "paper"],
         actions=[("Send thank-you note to co-authors", ago(66), ago(67)), ("Submit camera-ready version", ago(60), ago(60)),
                  ("Book workshop travel", ago(41), ago(38)), ("Prepare the poster", ago(31), ago(33)), ("Share slides internally", ago(28), ago(28))],
         body="## Wins\n- Accepted on first submission\n\n## Lessons learned\n- Reviewers loved the error analysis section — lead with it next time"),
]


def main() -> None:
    data = Path(os.environ.get("FOLIO_DATA_DIR", "./data"))
    data.mkdir(parents=True, exist_ok=True)
    store = Store(data / "folio.db")
    extra = [dict(title=f"Standup notes {i}", category="work", note_date=ago(i * 4 + 2), tags=["standup"], body="Quick notes.")
             for i in range(2, 30)]
    for e in ENTRIES + extra:
        actions = e.pop("actions", [])
        note = store.create_note(e)
        saved = store.add_actions(note["id"], [{"text": t, "due": d} for t, d, _ in actions], source="manual", today=ago(90))
        for s, (_, _, done) in zip(saved, actions):
            if done:  # True, or the day it was finished
                store.update_action(s["id"], {"done": True, "today": done if isinstance(done, str) else None})
    print(f"Seeded {len(ENTRIES) + len(extra)} entries into {data / 'folio.db'}")


if __name__ == "__main__":
    main()
