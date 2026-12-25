# Job Match Agent

This agent reads a job posting, checks it against my real skills and projects, and tells me whether to apply. If the job is worth it, the agent drafts a cover note that I edit, approve or reject.

![The result page for a made-up job, showing the verdict, score, requirements and cover note](docs/screenshot.png)

*The company, profile and job in this screenshot are made up.*

## How it works

1. I paste a posting into the web page.
2. Python looks for scam signs, such as a joining fee. This step uses no AI.
3. The agent (Gemini) reads the posting and picks its tools. There is no fixed order: it chooses the next tool from what the last one returned.
4. The agent marks each requirement as met, partial or missing, and names the fact in my profile that proves it.
5. Python calculates the score and the verdict: apply, skip or check first.
6. If the verdict is apply, the agent drafts a cover note. It waits for me.

Three rules keep it honest:

- **It cannot invent a profile entry.** Every "met" or "partial" must point to a real entry in `profile.json`, or Python rejects it.
- **It does not choose its own score.** The model judges each requirement and plain Python does the maths.
- **It cannot apply or send anything.** No such tool exists.

### The score

A must-have counts 2 points and a nice-to-have counts 1. Met earns all the points, partial earns half and missing earns none. A score of 60 or more means apply. Any blocker, such as "2024 graduates only", means skip. Any scam sign means check first.

## The six tools

| Tool | What it does |
|---|---|
| `search_profile` | Finds facts in my profile that match a skill |
| `get_project` | Opens the full details of one fact |
| `find_past_applications` | Shows whether I already applied to this company |
| `ask_person` | Saves a question when the posting leaves out something important |
| `save_assessment` | Checks the evidence, calculates the score and saves the result |
| `save_cover_note` | Saves a draft that waits for my approval |

## Run it

You need Python 3.12 and a Gemini API key from Google AI Studio. The commands are for PowerShell.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Put your key in `.env`, after `GEMINI_API_KEY=`. Then add your own facts to `profile.json`, in this format:

```json
[
  {
    "fact_id": "library_api",
    "type": "project",
    "name": "Library API",
    "details": "What you built, how, and what happened.",
    "skills": ["Python", "FastAPI"],
    "link": ""
  }
]
```

`type` is `skill`, `project`, `education` or `certificate`. Leave out your phone number, email, address and marks.

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app
```

Open http://127.0.0.1:8000. The API can be tried at http://127.0.0.1:8000/docs.

To run the tests, which never call Gemini:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

## Test results

Not measured yet. `evaluate.py` will compare the agent's verdicts with my own on 20 real postings: ten for tuning and ten kept aside for one final test. The numbers will be copied here from `results.md`.

## Known limits

- I paste the text of a posting. The agent does not open links or read PDFs.
- It does not look up companies, so I check them by hand.
- A real `fact_id` proves that the entry exists, not that the judgement is right. A person still reviews it.
- A posting could still influence the model's judgements. It cannot set the score directly, use a made-up `fact_id` or send anything.
- The scam check uses simple patterns, so it can miss a scam or flag a normal sentence.
- The agent's questions are shown, but they cannot be answered in the app yet.
- The app has no sign-in. It is meant to run on your own computer only.
- On Gemini's free tier, Google may use what is sent. Remove personal details from postings first.

## Built with

Python, FastAPI, Pydantic, SQLite, pytest and the Gemini API. The web page is plain HTML, CSS and JavaScript, with the Inter font ([licence](app/static/fonts/LICENSE.txt)).

I built it with Claude Code, which wrote most of the code from a step-by-step plan.
