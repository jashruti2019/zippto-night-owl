## Where AI helped

I used Claude (Anthropic) to move fast: it wrote most of the SQL, Python and dashboard code, and a first draft of this report. I treated its work as a draft to be tested, not as an answer. My job was to question it, break it and decide what was good enough to ship.

## How I checked it

- **I asked what a real user would ask.** I tested the chat with my own questions, which is how I found its worst bug.
- **I tested where it matters.** I ran the app on my laptop and then on the live server, where a problem appeared that my laptop never showed.
- **Every answer was calculated twice.** A second program, sharing no code with the first, recomputed all 12 answers from the raw file. All 12 match.
- **I recalculated the key numbers in pandas.** The 12 answers, the ₹21.52 night loss and the weekly lift are rebuilt in the notebooks folder. Claude wrote the code; I ran it, checked every result against the report, and wrote the notes on the decision and on what could be wrong.

## Where it was wrong

**A confident wrong answer.** I asked the chat for "average sales". It replied ₹9.7 crore, which is the total. The real average is ₹558.37 per order. It was ignoring words it did not understand and answering anyway. A CFO could have acted on that number. The chat now says when it cannot use a word.

**A fix that went too far.** After that, it refused questions it could have answered, such as cancelled orders. I pushed back, because a tool that keeps saying no is not useful either. It now answers those too.

**Fine on my laptop, frozen online.** The live app hung because it loaded every order into memory, probably too much for a free server. It now reads from a database file and opens normally.

**What I learned:** AI is fast, but it can sound equally sure when it is right and when it is wrong. Checking it is the real work.
