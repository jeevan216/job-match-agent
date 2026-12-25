# job-match-agent

A student project. Its owner must be able to explain every part of it in an interview.

## Rules

- Show a short plan before writing code, and keep functions small.
- Tests must never call the real Gemini API.
- Never read, print or commit `.env`.
- The agent must never apply for a job or send a message.
- Never add a skill or project to `profile.json` that the owner did not give you.
- After each step, explain what you built in simple words and ask two questions
  to check the owner understood.

## Commands (PowerShell, from this folder)

- Start everything: double-click `start.bat`
- Run the app: `.venv\Scripts\python.exe -m uvicorn app.main:app`
- Run the tests: `.venv\Scripts\python.exe -m pytest -q`
