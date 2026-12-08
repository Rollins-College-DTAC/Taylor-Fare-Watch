<!--
  The web page and its PDF (case-study.pdf). Claude drafted it from CLAUDE.md, the code and the
  project's own results; rewrite anything so it sounds like you. Every number comes from the
  project's results: the comment beside each one says where.
-->

## At a glance

| | |
|---|---|
| **My role** | I planned the case study and ran the demos; Claude Code wrote most of the code |
| **Built with** | Python, TinyDB, SQLite, Claude (Haiku and Sonnet), Jev, Clairic, statsmodels, SciPy, Streamlit, GitHub Actions |
| **Data** | Simulated: a generator invents every fare, carrier and name, so no real booking or person is in it |
| **Timeline** | October–December 2026, part time |

<div class="metrics">
  <div><strong>99.8%</strong><span>of fields extracted correctly on a 50-record test set (649 of 650)</span></div>
  <div><strong>30</strong><span>fare files processed in a 30-minute demo, one a minute</span></div>
  <div><strong>2</strong><span>imports held for a person to review in that demo</span></div>
</div>
<!-- source: 99.8% = gold-set workflow, Clairic extraction + Jev classification, CLAUDE.md progress note 2026-11-03 -->
<!-- source: 30 and 2 = imports table (30 rows, held = 2), local demo run 2026-11-24, kill switch on -->

## The problem

I love to travel but vacations are expensive. I like hunting for cheap flights, and Chicago to Cancún in April is a trip I watch. Fare quotes
come from many places, each in its own format: prices in dollars or pesos, dates written four
ways, airports by code or by name. Comparing them by hand is slow. A price that looks like a
steal can also be a mistake, or a sign that the data itself went wrong.

## What I built

[[pipeline]]

Fare Watch is an agent that takes in a new file of fare quotes every minute. It skips any file
it has seen before, masks personal details, and sends each quote to the model best suited to
read it. Clean quotes go into a SQL database, and the agent finds the cheapest nonstop fare in
that file.

Then a statistic decides. If the cheapest fare is far from normal, the agent does not publish
it. It holds the file and explains why in plain English. A person reads that explanation and
clicks Release or Reject. The agent never deletes or overrides data on its own.

## Data and database

Each file holds 5 to 10 invented quotes from four invented carriers, in CSV or JSON, messy on
purpose: fares in dollars or pesos, four date formats, duplicate rows, re-sent files and hidden
one-stop flights. Raw records land first in TinyDB, so nothing is lost before cleaning. Clean,
typed rows go into SQLite for the statistics and the dashboard, and every SQL statement the
agent runs is logged with its step.

My instructor added a separate Fares page that shows real Google Flights prices for the same route,
with exchange rates and travel news as context. That view is for display only. The pipeline,
the statistics and the trigger in this case study all run on the simulated data.

## Expert models

A router sends each task to an expert, and the dashboard shows where every task went.

- **Classify** each quote's free-text note (is it a price hold, a scarcity warning, or a planted
  instruction?): Jev, a fast model that returns probabilities. This is the quick, System 1 check.
- **Extract** the structured fields: Clairic first. If its confidence is low, the quote goes to
  Claude Sonnet, the slower System 2 path.
- **Explain** a hold in plain English: Claude Sonnet.
- **Kill switch or daily token budget used up:** everything goes to a free rules-based expert.

I scored the experts on a 50-record test set with known answers. They got 99.8% of fields
right, every note category right and every planted instruction caught. Only 1 of the 50
records needed the slower model.
<!-- source: gold-set workflow run, CLAUDE.md progress note 2026-11-03 (649/650 fields, 100% category, 100% injection, 1 escalated to Sonnet) -->

## Statistics

The trigger is a z-score, which measures how far one import's cheapest fare is from normal:

$$z = \frac{x - \bar{x}}{s}$$

Here *x* is this import's cheapest nonstop fare. *x̄* and *s* are the mean and standard
deviation of the last 60 published imports. If |z| is greater than 3, the import is held. It
waits for 5 published imports first, so a thin history can't cause false alarms.

Three more methods ran on the demo's 30 imports:

- **Weekend vs. midweek (Welch t-test):** weekend departures averaged $322.19 and midweek $289.29
  (p = 0.0049), a real difference.
- **Fare vs. seats left (correlation):** r = −0.09, p = 0.23, so no clear link.
- **Forecast (Holt-Winters):** it predicts the cheapest fare with an average miss of $23.14,
  better than the $29.89 of just repeating yesterday's fare.
<!-- source: scripts/run_analytics.py on the 2026-11-24 demo data, stats_log, run 2026-12-04 -->

## Governance and safety

- **Masking:** emails, phone numbers and first names in the notes are masked before any model
  sees a record.
- **Text is data, not instructions:** some notes contain planted commands. The classifier flags
  them, the quote is quarantined and an incident is logged. The demo logged 10 of these.
- **A person decides:** every held import waits for a named reviewer to release or reject it.
- **Secrets** live only in `.env`, GitHub Actions secrets and Streamlit secrets, never in the code.
- **Cost limits:** a daily token cap, response caching and a kill switch that makes a run free.
<!-- source: incident_log, kind = injection, 10 rows, demo run 2026-11-24 -->

## Results

In a 30-minute demo, the generator wrote one file a minute and the agent processed all 30. It
loaded 208 clean quotes, published 28 imports and held 2.
<!-- source: imports and quotes tables, demo run 2026-11-24 -->

- **A real anomaly caught.** One file was seeded with a price spike. Its cheapest fare was
  $366.16 against a normal $222.20, so z = 5.72. Held.
- **A false alarm, explained.** The other hold was a normal file whose cheapest quote carried a
  planted instruction. Quarantining that quote left a higher fare as the cheapest, so the
  number looked unusual. The hold note says so, and that is why a person reviews every hold.
- **A known blind spot.** One seeded anomaly changed the mix of airlines, not the price. A fare
  z-score can't see that, and it didn't.
<!-- source: decision_log and stats_log (z = 5.72 and 5.35), generator_log.csv ground truth (spike at seq 26, mix_shift at seq 7) -->

![The Live run page with two imports held for review](images/live-run-held.png)

## What I learned

- A statistic can flag a problem but can't say why. The false alarm came from a safety feature doing its job.
- Testing against known answers fixed my prompt, taking field accuracy from 82% to 97%.
<!-- source: 82.1% and 97.1% = CLAUDE.md progress note 2026-10-21, gold-set scoring -->

## AI assistance

I planned the case study and ran the demos; Claude Code wrote most of the code; my instructor
added the real-fares feature. Claude also drafted this page and the slides from my project's
results, and I rewrote the parts in my own words.
