# Verbatim: Demo Video Production Script (≤ 3:00)

This file has everything needed to make the demo video:

- the voiceover, ready to record;
- scene-by-scene direction: visuals, AI prompts, transitions, VFX and SFX;
- a master prompt to paste into an AI video or image generator.

**One rule shapes the whole video.** Devpost asks for "a complete run of the agent, including the human checkpoint". So the video uses two kinds of footage:

| Tag | What it is | Made with |
|---|---|---|
| **[AI]** | Mood b-roll: bakery, paper, light. Never shows the product. | AI image → image-to-video generator |
| **[MG]** | Motion graphics: titles, the evidence ladder, numbers. | Editor (After Effects, CapCut, DaVinci, Canva) or an AI motion tool |
| **[SCREEN]** | Real recording of the running app. Judges must see the real thing. | Screen recorder (OBS, ScreenStudio, Loom) |

Never let an AI generator draw the Verbatim interface. It will invent buttons and numbers. Every frame of the product must be a real screen recording.

---

## 1. Master Prompt (Paste Into the AI Video Tool)

Use this as the project-level prompt or "style reference" in your generator. Then add the per-shot prompt from section 4 after it.

```text
PROJECT: A 3-minute explainer for "Verbatim", an AI agent that helps startup
founders tell real customer evidence apart from polite compliments. The demo
story follows a founder interviewing independent French bakery owners about
unsold bread.

LOOK: Calm, editorial, premium documentary. Warm natural morning light, soft
shadows, shallow depth of field, subtle 35mm film grain. Feels like a
high-end food magazine crossed with a thoughtful product film. Never neon,
never sci-fi, never "glowing AI brain".

PALETTE (strict): ivory #F7F3EB backgrounds, charcoal #1F1F1F for type and
deep shadows, sage green #6B7F6E for "real evidence", terracotta #C47F5A for
"warning / look again", sand #D9CDBD and ochre #A9843F as supporting warm
tones. Flour dust, linen, kraft paper, wood, crusty bread textures.

TYPE ON SCREEN: Clean grotesk sans-serif for headings (Schibsted Grotesk
style), elegant serif italic for spoken quotes (Newsreader style). Sentence
case. Generous margins. Left-aligned.

CAMERA: Slow, deliberate moves only: gentle push-ins, slow lateral dolly,
top-down overheads. No shaky cam, no fast spins. 16:9, 1920x1080, 24 fps for
b-roll.

MOTIF: A large terracotta opening quotation mark (“) is the brand symbol.
Use it as the transition device: it wipes across frame, or a shape in the
scene match-cuts into it.

MOOD ARC: curious → uneasy (compliments feel too good) → clarity (evidence
is counted honestly) → confident, warm ending.

AVOID: readable fake UI, fake brand logos, real people's likeness, text
generated inside the image, robots, holograms, blue-purple gradients, stock
"business handshake" clichés, extra fingers, warped bread, gibberish lettering.
```

**Negative prompt** (for tools that take one):

```text
text, letters, watermark, logo, UI, screen with writing, neon, hologram,
robot, cyberpunk, blue purple gradient, oversaturated, plastic skin, extra
fingers, deformed hands, warped objects, lens flare spam, shaky camera
```

---

## 2. Timeline at a Glance

| # | Time | Type | Beat |
|---|---|---|---|
| 1 | 0:00–0:08 | [AI] | Hook: a baker says "I love the idea" |
| 2 | 0:08–0:20 | [AI]+[MG] | The compliment trap |
| 3 | 0:20–0:30 | [MG] | Title: Verbatim |
| 4 | 0:30–0:42 | [SCREEN] | Locked hypotheses |
| 5 | 0:42–0:58 | [SCREEN]+[MG] | Consent, pseudonymization, grounded quotes |
| 6 | 0:58–1:12 | [MG]+[SCREEN] | The evidence ladder |
| 7 | 1:12–1:24 | [SCREEN] | Human checkpoint: the blind call |
| 8 | 1:24–1:40 | [SCREEN] | The reveal |
| 9 | 1:40–1:52 | [SCREEN] | Bias Mirror |
| 10 | 1:52–2:06 | [SCREEN] | Steelman gate (HTTP 422) |
| 11 | 2:06–2:22 | [SCREEN] | Decision, tripwire, approval queue |
| 12 | 2:22–2:38 | [SCREEN]+[MG] | Free, offline, time saved |
| 13 | 2:38–2:52 | [AI]+[MG] | Close |
| 14 | 2:52–3:00 | [MG] | End card (no voice) |

Total: 3:00. If you run long, trim scene 6 first, then scene 12.

---

## 3. Voiceover Script (Record This)

About 350 words, for about 2:45 at a calm 130 words per minute, which leaves room for pauses and the music-only end card. Pauses are marked with `/` (short) and `//` (long). Words in **bold** take light stress.

> **[1]** Every founder hears it. / "I **love** the idea. / I'd totally pay for that." //
>
> **[2]** It feels like validation. / Most AI summarizers count it as validation. / And founders spend a year building the wrong thing. //
>
> **[3]** This is Verbatim. / An evidence agent for customer interviews / that hears what customers **said**, / not what you hoped. //
>
> **[4]** Our demo founder is building Fournil: / demand forecasting for independent bakeries. / Three hypotheses, / **locked** before the evidence comes in, / so the goalposts can't move. //
>
> **[5]** Eight interviews go in. / Names and phone numbers are swapped for placeholders **on your machine**, / before any model sees them. / Then the agent pulls out quotes / and checks every one against the transcript. / If a quote isn't really there, / it never reaches the board. //
>
> **[6]** Each quote is graded on an evidence ladder. / A compliment scores **zero**. / A hypothetical, half a point. / A real cost they already pay scores four. / Python does the counting. / The model never picks the verdict. //
>
> **[7]** Now the human checkpoint. / Hypothesis two: / would bakery owners pay thirty euros a month? / Six quotes say yes. / So I make my call, / **blind**. / Supported. / Eighty percent. / Lock it in. //
>
> **[8]** And the agent says: / **Not enough evidence.** / All six "yes" quotes were compliments or hypotheticals. / The one strong quote on the board / points the other way. //
>
> **[9]** The Bias Mirror adds one more thing. / Some of the people cheering for this idea / are friends or family. / Worth a second look. //
>
> **[10]** Say I still want to mark it Supported. / The server refuses / until I answer the strongest case **against** it. / You can overrule the agent. / You can't skip the thinking. //
>
> **[11]** I log a decision with a tripwire: / if a future interview crosses the line, / this hypothesis reopens. / Follow-up emails wait in an approval queue. / Verbatim has **no** code that sends email. / You export, / you send. //
>
> **[12]** It runs on Groq's free tier, / or fully offline with Ollama. / The cost meter reads zero euros. / By our estimate, / it saves about an hour and a half / for every six interviews. //
>
> **[13]** Customers will always be kind. / Verbatim makes sure you only count / what they actually **did**. // Verbatim. / Hear what customers said.

**Recording tips:**
- Record each numbered block as its own take. It makes editing to picture much easier.
- Leave 1 second of silence before and after each block.
- Voice style: warm, unhurried, a little dry on the punchlines ("Lock it in." / "Not enough evidence.").
- If you use an AI voice: choose a natural documentary narrator. Use stability around 50% and style around 20–30%. Generate block by block.
- Scene 9 is written so it stays true whatever the exact count is. If the screen shows a clear number (for example "2 of the 3 people"), you may read that number out instead.

---

## 4. Scene-by-Scene Direction

Format for every scene:
- **VO**: block number from section 3.
- **Visual**: what is on screen. [AI] scenes include the generator prompt.
- **On-screen text**: captions or titles added in the edit.
- **Transition (in)**: how we arrive from the previous scene.
- **VFX / motion**: what moves in post.
- **SFX**: sound design under the VO.

### Scene 1: The Hook (0:00–0:08) [AI]

- **VO:** [1]
- **Visual:** dawn inside a small artisan bakery. A baker in a linen apron pulls a tray of baguettes from a stone oven. Steam rises through a shaft of window light. Cut to a close-up: the baker smiles politely at someone off-camera.
- **AI prompt, shot 1a (5 s):**
  ```text
  Interior of a small French artisan bakery at dawn, a baker in a linen apron
  slides a wooden peel of golden baguettes out of a stone oven, steam and
  flour dust drifting through a single shaft of warm window light, slow
  push-in, shallow depth of field, documentary realism, 35mm film grain,
  ivory and charcoal tones with warm ochre highlights
  ```
- **AI prompt, shot 1b (3 s):**
  ```text
  Close-up of a bakery owner's face, mid-40s, flour on cheek, giving a warm
  polite smile and a small nod toward someone off-camera, soft morning light,
  shallow depth of field, gentle slow push-in, natural skin texture
  ```
- **On-screen text:** at 0:03, the quote types on in serif italic, ivory on a soft dark vignette: *"I love the idea. I'd totally pay for that."*
- **Transition (in):** open from black. Sound leads the picture by 0.5 s (oven door creak before the image).
- **VFX / motion:** slow 105% scale push across both shots. Light film grain overlay. The quote types on letter by letter in sync with the VO.
- **SFX:** quiet bakery ambience (oven hum, distant street). Heavy oven door creak. The crackle of a crust. A soft typewriter tick per word on the quote.

### Scene 2: The Compliment Trap (0:08–0:20) [AI]+[MG]

- **VO:** [2]
- **Visual:** speech-bubble cards ("Love it!", "So smart!", "I'd pay for that!") float up and stack into a tall bar labelled *Validated*. On "the wrong thing", the bar cracks like dry bread crust and crumbles into flour dust.
- **AI prompt, background plate (5 s, loop it):**
  ```text
  Top-down view of a rustic wooden bakery table dusted with flour, a few
  scattered handwritten note cards on kraft paper with no readable text, soft
  warm overhead light, very slow drift, empty space in the centre for
  graphics, ivory and sand palette
  ```
- **[MG] build:** cards are ivory rounded rectangles (14 px radius) with charcoal sans text and a soft shadow. They stack into a bar topped by a sage "Validated ✓" label. At 0:17 the bar turns terracotta, cracks, and dissolves into a particle burst of flour.
- **On-screen text:** "Compliments ≠ evidence" fades in, left-aligned, as the dust settles.
- **Transition (in):** match cut. The quote from scene 1 shrinks into the first speech bubble.
- **VFX / motion:** cards spring up with slight overshoot (ease-out-back). Crack effect: a displacement map plus particle emitter with flour-coloured particles (#F7F3EB, #D9CDBD).
- **SFX:** a soft "pop" for each card, rising slightly in pitch each time (builds false excitement). Crust crack plus a low thud on the collapse. A whoosh of dust. The ambience drops to near silence for half a second.

### Scene 3: Title Reveal (0:20–0:30) [MG]

- **VO:** [3]
- **Visual:** ivory screen. A large terracotta “ glyph draws on stroke by stroke. Then the wordmark **Verbatim** writes in beside it in charcoal grotesk. The tagline fades up underneath: *Hear what customers said, not what you hoped.*
- **On-screen text:** "Verbatim" and the tagline above.
- **Transition (in):** the flour dust from scene 2 is pulled into the centre of the frame and forms the “ glyph (particle convergence).
- **VFX / motion:** glyph stroke reveal (trim path, 0.8 s). Wordmark letters rise 8 px with a stagger and settle. Very subtle paper texture on the ivory.
- **SFX:** a reversed-whoosh "inhale" as the particles converge. A clean, warm single piano note or soft bell on the glyph landing. Music bed begins here (see section 5).

### Scene 4: Locked Hypotheses (0:30–0:42) [SCREEN]

- **VO:** [4]
- **Visual:** screen recording of `/p/1/hypotheses`. Show H1 (unsold bread is a costly daily pain), H2 (owners would pay €30/month) and H3 (the owner decides daily quantities), with their lock state.
- **On-screen text:** lower-third, "Demo project: Fournil · 8 bakery interviews". Callout on H2: "Remember this one."
- **Transition (in):** the “ glyph slides left and wipes the screen recording in behind it (shape wipe, 0.5 s).
- **VFX / motion:** present the browser inside a floating ivory frame with soft shadow on a sand background (the ScreenStudio "device frame" look). Smooth zoom to 140% on the hypothesis list. A padlock icon pulses once next to the lock state.
- **SFX:** soft UI click on cursor moves. A satisfying metallic "lock" clack as the padlock pulses.

### Scene 5: Privacy and Grounded Quotes (0:42–0:58) [SCREEN]+[MG]

- **VO:** [5]
- **Visual, part A (0:42–0:49):** `/p/1/interviews`, showing the consent gate and the interview list. [MG] overlay: a transcript line where a name and a phone number visibly morph into `[PERSON_1]` and `[PHONE_1]` tokens, with a tiny "on this device" laptop icon.
- **Visual, part B (0:49–0:58):** `/p/1/board`. Open the transcript drawer on one card so the quote highlights inside the original transcript.
- **On-screen text:** "Pseudonymized locally, before any model call" (part A). "Every quote checked against the transcript" (part B).
- **Transition (in):** a horizontal slide (push left) continues the motion from scene 4.
- **VFX / motion:**
  - Part A: the PII tokens glitch-swap with a 3-frame RGB split in sage.
  - Part B: zoom into the drawer, and a sage highlight sweeps across the matched quote like a highlighter pen.
- **SFX:** a soft "scramble" tick for the token swap. A paper page-turn as the drawer opens. A gentle "confirm" tick when the highlight completes.

### Scene 6: The Evidence Ladder (0:58–1:12) [MG]+[SCREEN]

- **VO:** [6]
- **Visual:** [MG] a vertical ladder of six rungs, L0 at the bottom to L5 at the top. Each rung has a horizontal weight bar: L0 = 0, L1 = 0.5, L2 = 1, L3 = 3, L4 = 4, L5 = 5. Two real quotes from the demo data slide onto their rungs:
  - L0, terracotta: *"I love the idea, it sounds brilliant…"* (weight 0)
  - L4, sage: *"we throw away around 45 baguettes every evening…"* (weight 4)
- Final 3 s: cut to the real `/p/1/board`, showing graded cards with their level badges.
- **On-screen text:** at the end, "Python does the counting. The model never picks the verdict."
- **Transition (in):** the board from scene 5 blurs and darkens 30%. The ladder builds on top of it (overlay fade).
- **VFX / motion:** rungs draw in from the bottom, one per beat. Weight bars fill with ease-out. When "zero" is spoken, the compliment card drops onto L0 with a slight bounce and its bar stays empty, which is the visual punchline.
- **SFX:** a woody "tock" per rung, rising like a marimba scale. A flat "thud" for the L0 card. A bright, satisfying chime for the L4 card.

### Scene 7: The Blind Call (1:12–1:24) [SCREEN]

- **VO:** [7]
- **Visual:** `/p/1/verdict/2`. The founder selects **Supported**, sets confidence to **80%**, and clicks **Lock in my call**.
- **On-screen text:** top-left tag, "Human checkpoint". Caption, "The agent's answer is hidden until you commit."
- **Transition (in):** hard cut on the beat. After the music builds in scene 6, the cut lands on silence, which signals "this is the important part".
- **VFX / motion:** slow, steady zoom toward the verdict controls. Add a subtle vignette that darkens the frame edges (focus). On "Lock it in", a quick 2-frame white flash and a tiny camera shake (2 px).
- **SFX:** music drops to a low sustained pad (tension). Deliberate cursor clicks. Rising heartbeat-like low pulse. A heavy rubber-stamp "THUNK" on "Lock it in".

### Scene 8: The Reveal (1:24–1:40) [SCREEN]

- **VO:** [8]
- **Visual:** the reveal panel shows the agent's verdict, **Not enough evidence**, next to the founder's call, with the computed counts. Scroll to show the six supporting cards (L0/L1) and the one contradicting strong card.
- **On-screen text:** a side-by-side split appears briefly: "You: Supported, 80%" vs. "Evidence: Not enough evidence".
- **Transition (in):** card-flip. The locked blind call rotates 180° in 3D to reveal the agent verdict (if your editor can't do this, use a fast zoom-through).
- **VFX / motion:**
  - Half-second freeze-frame on the verdict, with a terracotta outline drawn around it.
  - The six supporting cards get a quick stagger highlight (terracotta).
  - The single strong card gets a sage highlight.
- **SFX:** silence for 0.3 s before the reveal. Then a low cinematic "boom" with a soft reverse cymbal. Paper-flip sound on the card flip. The music returns gently, now in a minor key.

### Scene 9: Bias Mirror (1:40–1:52) [SCREEN]

- **VO:** [9]
- **Visual:** zoom into the Bias Mirror note on the H2 screen. It ends with "— worth a second look."
- **On-screen text:** none extra. Let the real note be the text. Add a thin terracotta underline that draws beneath it.
- **Transition (in):** smooth zoom (continuous from scene 8, no cut).
- **VFX / motion:** subtle mirror-sheen sweep across the note (a diagonal light streak, 0.6 s). Background blur on everything else.
- **SFX:** a soft glassy shimmer on the sheen. A light pencil-scratch on the underline.

### Scene 10: Steelman Gate (1:52–2:06) [SCREEN]

- **VO:** [10]
- **Visual:**
  - Select **Supported** as the final verdict with the Steelman answer left empty, then click **Save final verdict**.
  - The server rejects it with: *"Answer the Steelman the No before marking this Supported"*.
  - Then type a short answer in the Steelman box, which shows the gate opens once the founder engages.
- **On-screen text:** small badge, "Server-side rule · HTTP 422". Caption, "You can overrule the agent. You can't skip the thinking."
- **Transition (in):** quick whip-pan left (motion blur, 6 frames).
- **VFX / motion:** the error message gets a gentle horizontal shake (the "no" gesture). Zoom on the Steelman text box while typing.
- **SFX:** a muted "denied" double-thunk (not a harsh buzzer). Keyboard typing, slightly sped up. A soft "unlock" click when the answer is in.

### Scene 11: Decision, Tripwire, Approval Queue (2:06–2:22) [SCREEN]

- **VO:** [11]
- **Visual:** three quick vignettes, about 5 s each:
  1. `/p/1/decision`: record a decision with a tripwire on H2.
  2. `/p/1/actions`: a follow-up email draft waiting for approval, with the export options (.eml / mailto / .md).
  3. `/p/1/report`: the report with the Customer Language Bank.
- **On-screen text:** "Tripwire: reopens H2 automatically" → "Nothing is sent without you" → "Report: export only".
- **Transition (in):** each vignette arrives by a vertical slide-up (like turning pages in a notebook). Keep the direction consistent.
- **VFX / motion:** a thin terracotta "tripwire" line draws across the decision card and twangs once. On the actions page, a padlock-on-envelope icon pops in next to the queue.
- **SFX:** a taut wire "twang". Paper slide for each transition. A soft envelope sound for the approval queue.

### Scene 12: Free, Offline, Time Saved (2:22–2:38) [SCREEN]+[MG]

- **VO:** [12]
- **Visual:**
  - Zoom into the real cost meter in the app header.
  - Then a quick terminal shot of `make airplane-check`, if you have a real run of it.
  - [MG] two big figures to finish: "€0.00 model cost" (from the meter) and "~1.5 h saved per 6 interviews (estimate)".
- **On-screen text:** you **must** show the word "estimate" on the time-saved figure. Small source line: "Method: docs/TIME_SAVED.md".
- **Transition (in):** a fast zoom into the header from the report page (zoom-through).
- **VFX / motion:** numbers roll up like a counter. Groq and Ollama appear as simple text labels, not logos, to avoid brand misuse.
- **SFX:** a light mechanical counter tick on the roll-up. A wifi-off "blip" for offline mode. The music lifts into the major key here (resolution).

### Scene 13: Close (2:38–2:52) [AI]+[MG]

- **VO:** [13]
- **Visual:** back in the bakery, end of day. The same baker counts leftover baguettes into a crate and writes the number in a notebook. Real behaviour, not a compliment. Final beat: the notebook page match-cuts into the ivory end card.
- **AI prompt (5 s):**
  ```text
  Evening inside a small French artisan bakery, the baker in a linen apron
  counts leftover baguettes into a wooden crate and writes a number in a
  worn paper notebook, warm low golden light, calm and reflective mood, slow
  lateral dolly, shallow depth of field, documentary realism, 35mm film
  grain, ochre and charcoal tones, no readable text
  ```
- **AI prompt (3 s):**
  ```text
  Extreme close-up top-down of an open kraft paper notebook on a flour-dusted
  wooden counter, a pencil resting on it, warm light, very slow push-in,
  clean empty page, no text
  ```
- **On-screen text:** on "what they actually did", the notebook page holds a serif-italic line: *Count what they did.*
- **Transition (in):** a slow cross-dissolve (1 s). It is the only dissolve in the film, so it feels like an exhale.
- **VFX / motion:** the notebook page brightens to ivory and becomes the end-card background (match cut).
- **SFX:** evening ambience. Pencil on paper. The music swells gently to its final chord on "Verbatim".

### Scene 14: End Card (2:52–3:00) [MG]

- **VO:** none. Music tail only.
- **Visual:** ivory card showing:
  - the terracotta “ glyph and the **Verbatim** wordmark;
  - Live demo: verbatim-khaki-seven.vercel.app
  - Code: github.com/rohanjain1648/verbatim
  - a small line: "Built for the HETIC AI Agents for Founders hackathon".
- **Transition (in):** match cut from the notebook page (scene 13).
- **VFX / motion:** links fade up with 0.15 s stagger. Hold still for the last 3 s so judges can read them.
- **SFX:** final piano note decays naturally. Room tone to silence.

---

## 5. Music and Sound Design

- **Music bed:** warm, minimal, acoustic. Felt piano, soft pizzicato strings, light brushed percussion. 90–100 BPM.
  - **Arc:** curious (0:20) → tension pad (1:12) → minor-key reveal (1:24) → lift to major (2:22) → resolve (2:52).
  - Use royalty-free or AI-generated music you have the rights to. YouTube will flag copyrighted tracks.
- **AI music prompt:**
  ```text
  Warm minimal acoustic underscore for a thoughtful product documentary, felt
  piano and soft pizzicato strings, light brushed percussion, 95 BPM, starts
  curious and gentle, builds quiet tension around 1:10, a hushed minor-key
  moment at 1:25, lifts to a hopeful major resolution at 2:20, ends on a
  single sustained piano chord at 2:55, no vocals, 3 minutes
  ```
- **Mix levels:**
  - Voiceover peaks around −6 dBFS.
  - Music sits around −20 to −24 dB under voice and comes up to about −14 dB in gaps.
  - SFX are around −12 dB and never louder than the voice.
  - Duck the music 6 dB whenever the VO speaks (sidechain or auto-ducking).
- **SFX palette** (keep it consistent): paper, wood, pencil, bread crust, soft clicks, one stamp, one boom. No sci-fi beeps.

---

## 6. Captions and Typography in the Edit

- **Burn in captions.** Many judges watch muted. Use Inter or a similar sans at 42 px, charcoal on a 90% ivory pill, bottom-centre, two lines max.
- **Titles:** Schibsted Grotesk (or any clean grotesk), charcoal, sentence case.
- **Quotes:** Newsreader italic (or any elegant serif), always in quotation marks.
- **Colour meaning** stays the same as in the app: sage = counts as evidence, terracotta = look again. Never use them decoratively.
- **Safe area:** keep all text inside the 90% title-safe margin.

---

## 7. Screen-Recording Checklist

The [SCREEN] scenes need the real app running with the Fournil demo data. Either the hosted backend is awake (open the site and wait for the API banner to disappear), or you run it locally (`make local`, see the README).

Before recording:
- [ ] Browser window at 1440×900, zoom 110–125%, bookmarks bar hidden, extensions hidden, a clean profile.
- [ ] Record at 60 fps, 1080p or higher. Turn on cursor highlight. Move the cursor slowly and deliberately.
- [ ] Use a fresh demo session so H2 has no earlier blind call. The hosted mode gives every visitor a fresh sandbox.
- [ ] Do one rehearsal run of scenes 7–10, then record. The blind call can only be locked once per session.
- [ ] Record each scene as its own clip with 2 s of stillness at the start and end, for clean cuts.
- [ ] Do zooms in the editor, not in the browser, so they stay smooth.

Shot list, in click order:
1. `/p/1/hypotheses`: hover H1, H2, H3 and the lock state.
2. `/p/1/interviews`: the consent gate and the interview list.
3. `/p/1/board`: scroll the cards, then open the transcript drawer on one card.
4. `/p/1/verdict/2`: Supported → 80% → **Lock in my call**.
5. The reveal: scroll the counts and cards. Pause on the Bias Mirror note.
6. Final verdict Supported with the Steelman left empty → **Save final verdict** → the 422 message. Then type a Steelman answer.
7. `/p/1/decision`: record a decision with a tripwire on H2.
8. `/p/1/actions`: an approval-queue item and its export buttons.
9. `/p/1/report`: scroll to the Customer Language Bank.
10. The header cost meter in close-up. Optional: a terminal run of `make airplane-check`.

---

## 8. Truth Checklist (Read Before Export)

The video is part of the submission, so it must match the repo.

- [ ] No AI-generated frame shows the product UI. All product footage is a real recording.
- [ ] Every number on screen is either read from the real app (verdict, counts, cost meter) or labelled as an estimate (time saved).
- [ ] The Bias Mirror line matches what the screen actually says.
- [ ] No provider logos used as decoration. Groq and Ollama are named in text only.
- [ ] The AI-generated b-roll, music and any AI voice are listed in `docs/AI_DISCLOSURE.md`.
- [ ] Final length ≤ 3:00. Uploaded to YouTube or Vimeo as public or unlisted, and the link is added to `docs/DEVPOST.md`.
