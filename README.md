<div align="center">

<h1><img src="docs/images/banner.gif" alt="CRUCIBLE. The U is a melting pot: three streams run in, one for each model, and one runs out." width="100%"></h1>

### Claude, Gemini and GPT fight over your idea. The one that survives gets built.

Three rival AIs, one melting pot, in your terminal. Ask a question, watch them attack each other's answers<br>
until one is left, then let them build it, and have the result tested by a model that wants it to fail.

![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![No API keys](https://img.shields.io/badge/API_keys-none_needed-10B981)
![Models](https://img.shields.io/badge/models-Claude_·_Gemini_·_GPT-E08A63)
![Tests](https://img.shields.io/badge/tests-1%2C200%2B-06B6D4)

<img src="docs/images/hero.gif" alt="A debate from start to finish: the prompt is taken apart, the models research, attack each other's ideas, give up the weak ones and vote. The winner is unmasked, explained in plain words and built." width="100%">

[**Try it**](#try-it-in-one-minute) · [**How it works**](#how-a-debate-works) · [**It builds the winner**](#then-they-build-it) · [**Real results**](#what-came-out-of-it) · [**Ways to use it**](#seven-ways-to-use-it) · [**Questions**](#good-questions)

</div>

---

Ask one AI for ideas and you get the safe ones, and it likes all of them.

Here, every idea has enemies. Each model researches your question and pitches two ideas. Then they read each other's work with the names
removed, look for the product that already does it or the reason it cannot work, and **every author has to kill one of its own two ideas**.
What is left goes to a vote where nobody can win by voting for itself.

You get one idea that survived all of that, explained in words you can follow. Press `Enter` and they build it too.

## Try it in one minute

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which brings its own Python.

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/sbharatwaj3/crucible/main/install.ps1 | iex
```

**macOS or Linux**

```
uv tool install git+https://github.com/sbharatwaj3/crucible && uv tool update-shell
```

Open a new terminal and type **`crucible`**. It asks once where to keep everything it makes. Then press **`d`** for the demo.

![The home screen: the menu on the left, and on the right a live picture of what is chosen](docs/images/home.png)

The demo is free, needs no AI account and explains itself step by step. It plays a scripted debate, then really builds the winner: real files,
real git, real tests.

<details>
<summary><b>Connect your own AIs</b> (one is enough, two or three are better)</summary>

<br>

It drives the official command line tools with the plans you already pay for. There is no key to paste.

| | Install | Sign in |
| --- | --- | --- |
| Claude | `npm install -g @anthropic-ai/claude-code` | `claude auth login` |
| Gemini | [Antigravity](https://antigravity.google) | `agy login` |
| GPT | `npm install -g @openai/codex` | `codex login` |

**My models** on the home screen shows which are ready. With only one, three copies of it debate, each told to start from a different angle.

</details>

## How a debate works

| | Round | What happens |
| :---: | --- | --- |
| **1** | **Pitch** | Each model searches the web, throws away the obvious ideas and pitches two. They cannot see each other. |
| **2** | **Attack** | They read the ideas they did not write, with no names on them, and go for the weakest spot. Every hit costs health. |
| **3** | **Kill one, fix one** | Each author gives up one of its two ideas for good and rebuilds the other to survive the attacks. |
| **4** | **Vote** | They rank what is left, still blind. A vote for your own idea does not count. |
| **5** | **Blueprint** | The winner becomes a full plan. Only now do you find out whose idea it was. |

First, though, your prompt is taken apart in front of you, so you catch a misunderstanding before it costs you anything. Press `/` to answer
what is unclear, or to throw in a new rule at any moment.

![Your prompt, taken apart into what you want, what it must be, what it must not be and what is unclear](docs/images/prompt.png)

### The answer is written for you

A plan good enough to build from is hard to read. So a second model, one that did *not* write it, reads the plan and explains it: what it
is, what using it looks like, **which parts of your request it does not cover**, and the best reason it might fail.

![The result page in plain words](docs/images/result.png)

The full spec is one key away. `s` copies all of it with your prompt on top, ready for any other AI.

## Then they build it

If the winner is a program, `Enter` turns it into one. You see the plan first, and nothing is built until you say yes.

<img src="docs/images/siege.gif" alt="Building in the Colosseum: every part is a tower, and rivals fire on it with catapults" width="100%">

- **One builder, many advisers.** One model builds the whole program, so that everything fits together. The others say beforehand how they would do
  it, and attack the result. Several models writing at once cost far more and got in each other's way, so that is gone.
- **It always runs.** The first stage is a small version that already works, and each later stage adds to it. After every stage the tests run and the
  program is really started. If it has a page, the page is opened, checked for script errors, and the builder gets to see a picture of it.
- **Proof or shut up.** The finished whole is attacked by a model that did not build it, in a large project the hard stages too. The rivals take turns,
  and each attack has a time limit. **Opinions do not count:** an attack has to be a test, and it only counts if that test fails when *we* run it, twice.
- **No endless loops.** Everything an attack finds is repaired once, in one go. What is left, and bugs nobody would notice, go on a list of known
  problems and hold nothing up. Nobody waits for hours until a model is back just to be attacked by it.
- **An outage is only a pause.** If your internet drops, it waits, goes on by itself, and blames nobody.
- **As much as it needs.** A project is `quick`, `normal` or `full`. That decides the number of stages, the time the models may work before it stops and
  asks, and who does what: everyday models for everyday work, the strongest of each family for the plan and the hard parts.
- **You keep the scars.** The result is an ordinary git repository, and the attacks it withstood stay in it as tests.
- **Duels**, if you want one. Press `d` on a stage and all three models build it, attack each other's versions, and the best one stays.

![The plan before you say yes: the stages, who builds and attacks them, the size and its limit](docs/images/gate.png)

It works in your own projects too. `crucible feat "export to CSV"` builds on a separate branch, and your files, your branch and your unsaved
work stay exactly as they are.

## Four rooms

The same debate in four different places, each with rules of its own. Press `m` to walk from one to the next, even in the middle of a fight.

| | The debate | The build |
| :---: | :---: | :---: |
| **War room**<br>Originality and usefulness count the same.<br>*Good for anything* | ![War room](docs/images/warroom.png) | ![A foundry: molten metal runs into moulds](docs/images/foundry.png) |
| **Tribunal**<br>A judge checks the attacks.<br>*For things that must really work* | ![Tribunal](docs/images/tribunal.png) | ![A cathedral: every part is a stained-glass window](docs/images/cathedral.png) |
| **Colosseum**<br>Hits are 40% harder, and an idea at zero has to die.<br>*For something wild* | ![Colosseum](docs/images/colosseum.png) | ![A siege: every part is a tower](docs/images/siege.gif) |
| **Studio**<br>Quiet, and rewards focus.<br>*For small ideas and for reading* | ![Studio](docs/images/studio.png) | ![A drawing board: ink, and a red pencil](docs/images/drawing-board.png) |

All of it is text. No images, no browser, just a terminal. The picture adapts to what your computer can do; press `a` to choose how much moves yourself:
auto, full, light or still.

## What came out of it

Real runs, unedited.

**It invented** &nbsp; [*Life Class*](docs/examples/life-class/CHAMPION_BLUEPRINT.md), an unseen artist who draws your screen in pen while you
work, for "a small desktop toy that makes someone who works alone feel accompanied". The [ideas that died](docs/examples/life-class/GRAVEYARD.md) are the
best read.

**It planned** &nbsp; [*Signed Blind*](docs/examples/signed-blind/CHAMPION_BLUEPRINT.md), where a neighbour signs a promise to obey, leaves the room, and
teenagers decide, for "an evening at a small-town library that teenagers would choose over staying home".

**It built** &nbsp; [*Even Steven*](docs/examples/even-steven/README.md), which works out who owes whom after a trip, from
[a plan of 20 lines](docs/examples/even-steven/PLAN.md). Five parts and 132 tests in 14 minutes. On the way GPT broke it twice with real
failing tests, and both flaws were repaired. (That was version 0.2, which built parts side by side.)

**It was measured** &nbsp; with version 0.6, on a terminal app with three features, asked for in nine lines. Four stages and 120 tests in 1 h 46 min, 23 minutes
of that lost to an internet outage and a stuck test. To be fair: one Claude on its own built the same thing in 28 minutes, about as good, but with a flaw of
the kind the rivals had caught here. Version 0.7 attacks less and wastes less because of it, and has not been measured yet.

```
Ana   paid  █████████████████████████████████████                  84.50
      owed  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░                    80.73
...
To settle up, 3 payments:
  Ben pays 3.77 to Ana.
  Ben pays 6.96 to Cleo.
  Dan pays 47.32 to Cleo.
```

## Seven ways to use it

1. **Find an idea.** For a program, a business, an event, a gift, a game. It does not have to be software.
2. **Rescue an idea you have.** Say what it is and what worries you, and ask for the version that works.
3. **From idea to program.** Debate it, read the winner, press `Enter`.
4. **Build something you have already decided on**, without a debate. `crucible build plan.md`, or `crucible build "a timer that ..."`
5. **Add something to your project.** `crucible feat "a dark theme" --repo path/to/project`
6. **Let it work overnight.** `crucible ship "a tool for ..." --auto-ship` does everything without asking.
7. **Settle which model is best**, for you. `crucible history` keeps the score of who wins.

**A better prompt gets a better fight.** Describe a problem and not a product: "my friends and I never agree on where to eat" beats "a restaurant
app". Say what you have already tried. Say what it must not be.

<details>
<summary><b>All commands</b></summary>

<br>

```
crucible                              the app, with everything in it
crucible demo                         the demo, straight away
crucible run "A better way to share a car" --models claude=opus,gemini
crucible run "..." --models claude=opus,claude=sonnet,claude=haiku
crucible run "..." --mode tribunal --constraint "Under 100 euros" --kill "Apps"
crucible run "..." --headless         progress on stderr, the blueprint on stdout
crucible ship "A tool for ..."        debate it, show the plan, build the winner
crucible build plan.md --size full    build what you have decided on: quick, normal, full, or let it suggest one
crucible build "A timer that ..." -y  the same in your own words, without asking you at the plan
crucible ship --prompt-file idea.md   a long prompt comes from a file; `run` can do that too
crucible status                       how it is going, in a few plain lines, from any other window
crucible feat "Export to CSV"         something new in the project in this folder, on a branch of its own
crucible resume                       go on with a build that was stopped
crucible replay latest --speed 6      watch an old one again
crucible history                      past debates, and which model wins most
crucible folder                       where everything it makes is kept; add a path to change it
crucible --lead gpt                   GPT leads instead of Claude; also works with run, ship, build, feat and resume
crucible doctor --write-check         checks that every model answers and can change files
```

</details>

## Good questions

<details>
<summary><b>What does it cost?</b></summary>

<br>

Nothing on top of the plans you have. But it does use them: a debate takes 10 to 20 minutes and 12 to 18 long calls, a noticeable part of a five-hour
limit. If you already know what you want, skip it: `crucible build` asks each other model once and starts.

A build has a limit for its size: 30, 90 or 240 minutes of models working. Then it stops, what is there works, and `crucible resume` goes on. At the end
you see what each model used, in minutes and tokens. `--models best` uses the strongest models for everything, and costs accordingly.

</details>

<details>
<summary><b>If I quit in the middle, do the models keep running and use up my limit?</b></summary>

<br>

No. The models run as programs that belong to the app, and they end with it. Tested with all three real models: a twentieth of a second after `q`, or after
the app was killed outright, none was left. What they had used up to that moment is used. Freezing the picture with `space` is different: it
stops only the picture.

</details>

<details>
<summary><b>Who leads, and who gets how much of the work?</b></summary>

<br>

Claude leads unless you say otherwise: `--lead gpt` or `--lead gemini` for one run, or `"lead": "gpt"` in `~/.crucible/settings.json` for good. In a debate
the lead reads your prompt back to you and steps in first when somebody cannot write the winner up; all models still pitch, attack and vote alike. In a
build it judges the size, draws the plan and repairs it.

Before every run each CLI is asked how much of its limit is left, which costs nothing. `crucible doctor` shows it too. Work still goes to the model that is
best at it, unless another one has at least 35 points more left. At the end you see each model's share of the working time.

If a CLI does not say what is left, give it a weekly budget of new tokens in the same file, and Crucible counts its own use against it:
`"budgets": {"gemini": 3000000}`.

</details>

<details>
<summary><b>What happens when a model reaches its limit?</b></summary>

<br>

In a debate the others carry on and defend its ideas for it, and the screen says so. If only one is left, it debates itself. In a build another model goes on from the saved work. If all of them are out, the build says
until when it waits and goes on by itself, and `crucible resume` picks up one that you stopped.

</details>

<details>
<summary><b>What can the models touch on my computer?</b></summary>

<br>

In a debate they get web search and nothing else: no shell, no files, none of your connected accounts. One gap: with web research off, Gemini is
told not to search, but its tool has no switch that enforces it.

In a build they write code, and that code and its tests **run on your computer with your rights**, as with any coding assistant. What limits it:

- A model can only change files in its own copy of the project (Claude also has a scratch folder among the system's temporary files). If it touches a file
  outside its part, git tells us and it is undone.
- GPT and Gemini run commands in a sandbox without network. Claude can run nothing but the project's tests.
- Passwords and keys in environment variables are hidden from those tests.
- Only packages named in the plan you approved are installed, and only we use git, never a model.

</details>

<details>
<summary><b>Where do my results go?</b></summary>

<br>

Into one folder that you choose. Crucible asks the first time you start it, and suggests `Crucible - projects` beside the projects you already have:

```
Crucible - projects
├─ porch-light          every program it builds gets a folder of its own
├─ bakery-orders
└─ Debate results       one folder for each debate
```

To change it later, press `f` on the home screen or type `crucible folder "D:/somewhere/else"`. What was made before stays where it is. If you
work without a window and never chose, it is `crucible` in your home folder.

Each debate leaves four files:

- `CHAMPION_BLUEPRINT.md`: the winner in plain words, your prompt, and the full spec
- `BUILD_PROMPT.md`: paste it into any coding assistant
- `GRAVEYARD.md`: the ideas that died and exactly why
- `TRANSCRIPT.json`: everything

**Past debates** on the home screen plays any of them again, or takes you straight to the result.

</details>

<details>
<summary><b>Does it run on my machine?</b></summary>

<br>

It was developed and tested on Windows. macOS and Linux should work and have not been tried. It wants a terminal of at least 100 by 30
characters with full colour; Windows Terminal is fine. It builds Python and JavaScript projects. Rust and Go are recognised in a project of
yours, but that has not been tried.

If Windows Smart App Control refuses the small launcher, leave that setting alone: the installer notices and starts the program another way.
`TEXTUAL_ANIMATIONS=none` gives you a still picture.

</details>

<details>
<summary><b>Can I trust the winner?</b></summary>

<br>

More than a first answer, less than an expert. The plans are written by language models. Check the claims that matter before you build on them.

</details>

## Under the hood

One ordered stream of events feeds the screen, the history and the replay, and every picture is a pure function of the state and the time. That
is why you can switch rooms in the middle of an attack, and watch any old run again.

```
git clone https://github.com/sbharatwaj3/crucible && cd crucible
uv run crucible
uv run pytest -n auto
uv run ruff check .
uv run --with pillow python scripts/film.py      the pictures and films on this page
```

`CLAUDE.md` holds the rules of the codebase, [`docs/cli-flags-verified.md`](docs/cli-flags-verified.md) what the three tools really do, and
[`docs/design-direction.md`](docs/design-direction.md) why it looks the way it does. Built with [Textual](https://github.com/Textualize/textual).

---

<div align="center">
<sub>An independent project, not made or endorsed by Anthropic, Google or OpenAI. Names and marks belong to their owners.</sub>
</div>
