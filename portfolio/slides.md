<!--
  The Dec 8 deck: 8 slides for 5 minutes. Slides are separated by a line with only ---.
  Everything after "Note:" is a speaker note: press S during the talk to see notes and a timer.
-->

# Fare Watch

Every minute: find the cheapest nonstop fare to Cancún, and hold anything unusual for a person.

Taylor Boydston · Rollins College DTAC · Data Analytics with AI

Note:
20 seconds: Hi, I'm Taylor Boydston. Fare Watch is an agent that reads a new batch of fare
quotes every minute. It finds the cheapest nonstop flight from Chicago to Cancún. When a price
looks wrong, it stops and asks a person.

---

## The problem

- Fare quotes arrive in many formats: dollars or pesos, four date styles
- A "deal" can be a mistake, or bad data
- All data here is simulated

Note:
40 seconds: I like hunting for flight deals. Quotes come in every format, so comparing them by
hand is slow. And a price that looks amazing might be a mistake, or the data might be broken.
I wanted an agent that cleans this up and tells me when to look closer. Everything you'll see
is simulated, so no real bookings or people are in it.

---

## What I built

[[pipeline]]

It runs on its own, except one step: a person releases every hold.

Note:
45 seconds: A file arrives every minute. The agent skips repeats by their hash and masks
personal details. A router sends each note to Jev to classify and each quote to Clairic to
extract, with Claude Sonnet as the backup. Clean rows go to SQLite. Then a z-score decides:
publish, or hold for me.

---

## Live demo

fare-watch.streamlit.app

![The Live run page with two imports held](images/live-run-held.png)

Note:
65 seconds: Here's the live run. A new file just arrived, and each box is a step with its row
counts. Up top are two held imports. I open "Why it was held" to see the formula and the SQL.
I type my name and click Release. The import is published, and the log records who decided.
If the Wi-Fi fails, this screenshot shows the same two holds.

---

<p class="stamp">Held</p>

## The statistic decides

$$z = \frac{x - \bar{x}}{s} = \frac{366.16 - 222.20}{25.17} = 5.72$$

5.72 is more than 3, so the import was held for review.

Note:
40 seconds: This file's cheapest fare was $366, and normal was $222. That's 5.7 standard
deviations away, well past my limit of 3. It was a seeded price spike, so the hold was right.
My other hold was a false alarm. A quarantined quote made the price look high. The note said
so, and that's why a person always decides.

---

<p class="stamp">Simulated</p>

## Auto-book

<ol class="pipeline">
  <li>Set a watch: a top price or a z-score, plus a test card</li>
  <li>A published fare meets it: a pending booking</li>
  <li>A person confirms or declines</li>
</ol>

Test cards only. Nothing is really booked, and a held fare is never booked.

Note:
25 seconds: I added one traveler feature. On the Auto-book page I set a rule, like any fare under
$200, and a test card. When a published import meets it, the agent places a pending booking with
a made-up code, and I confirm it. It only takes test card numbers, and it never books a fare the
trigger held, because that one might be a mistake.

---

## Results

<div class="metrics">
  <div><strong>99.8%</strong><span>fields extracted correctly on a 50-record test</span></div>
  <div><strong>30 → 2</strong><span>files in a 30-minute demo, 2 held for review</span></div>
  <div><strong>p = 0.005</strong><span>weekend fares higher than midweek ($322 vs. $289)</span></div>
</div>

Note:
35 seconds: Three numbers. On a 50-record test with known answers, the experts got 99.8% of
fields right. In a 30-minute demo, 30 files came in and 2 were held. And weekend departures
cost more than midweek, $322 against $289, which a Welch t-test says is not chance.

---

## What I learned

- A statistic flags a problem; a person explains it
- Testing against known answers fixed my prompts: 82% → 97%

rollins-college-dtac.github.io/Taylor-Fare-Watch · github.com/Rollins-College-DTAC/Taylor-Fare-Watch

Note:
20 seconds: Two lessons. A number can flag something, but only a person knows why. And
scoring against known answers is how I found and fixed my prompts. Thank you, I'm happy to
take questions.
