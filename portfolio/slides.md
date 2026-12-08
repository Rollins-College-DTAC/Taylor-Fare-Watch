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
45 seconds: Here's what happens every minute. A new file of fare quotes lands. First, the
agent checks whether it has seen this exact file before. If it has, it skips it. Then it hides
any personal details, like names or phone numbers.

Next, a router decides which AI handles each part. Jev reads the seller notes and sorts them,
and it also catches anything that looks like a trick. Clairic pulls out the facts: the airline,
the date, the price. If Clairic isn't sure, Claude Sonnet steps in as a backup.

The clean results go into a database. Then one statistic decides: publish the fare, or hold it
for me. Everything runs on its own except that last step: a person releases every hold.

(Point at each pill, left to right.)

---

## Live demo

fare-watch.streamlit.app

![The Live run page with two imports held](images/live-run-held.png)

Note:
60 seconds: This is the live dashboard. Every minute a new file comes in, and each box is one
step, showing how many quotes went in and how many came out.

Up top, imports are on hold, waiting for me. If I open "Why it was held," I can see the exact
formula with the real numbers plugged in, and the database query behind it. Nothing is hidden.

I've checked it, so I type my name and click Release. Now the import is published, and the log
records that I made that call. That's the whole idea: the agent does the work, and a person
signs off.

(Say what you see: the live holds may differ from the screenshot. Release needs the reviewer
passcode; if you'd rather not type it, open "Why it was held" and say "here's where I'd type my
name and release it.")

(If the Wi-Fi fails, use the screenshot: "Here's what it looks like: two imports waiting for me
to review.")

---

<p class="stamp">Held</p>

## The statistic decides

$$z = \frac{x - \bar{x}}{s} = \frac{366.16 - 222.20}{25.17} = 5.72$$

5.72 is more than 3, so the import was held for review.

Note:
40 seconds: Here's how the agent decides. It takes this file's cheapest fare, $366, and
compares it to the recent average, $222. Prices normally move about $25 either way, so this one
is 5.7 of those steps away. My rule is anything past 3, so the agent held it and waited for me.
(Slow down here: people are reading the formula.)

It was right: this was a fake price spike I planted to test it. But my other hold was a false
alarm. A quote had been set aside as suspicious, so the real cheapest fare was missing and the
price looked high. The agent's note told me that.

So the number doesn't decide if a fare is wrong. It decides when I should look. (Pause.)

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
35 seconds: Three results. First, I tested the AI against 50 records where I knew the right
answers. It got 99.8% of the details right: 649 out of 650.

Second, in a 30-minute run, 30 files came in. The agent handled 28 on its own and held 2 for me
to check.

And third, a travel tip from my simulated data: weekend flights averaged $322, midweek $289. A
statistical test says that gap isn't chance. So if you can, fly midweek.

(If asked what p means: "It's the chance of seeing a gap this big if there were really no
difference. Here it's half a percent, so the difference is real." If asked about real flights:
"In my simulated data, yes. I'd need real fares to say for sure.")

---

## What I learned

- A number can flag a problem, but a person explains it
- Test AI against an answer key: one clearer instruction took it from 82% to 97%

rollins-college-dtac.github.io/Taylor-Fare-Watch · github.com/Rollins-College-DTAC/Taylor-Fare-Watch

Note:
20 seconds: Two things I learned. First, a number can tell you something looks wrong, but it
takes a person to know why. My false alarm proved that.

Second, test your AI against an answer key. Mine scored 82% at first. The answer key showed it
kept writing flight numbers with a space in them. One clearer instruction brought it to 97%.

Thank you, I'm happy to take questions.

(If asked what a prompt is: "It's the written instructions you give the AI. Being more
specific made it more accurate.")
