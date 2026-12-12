# Trove — notes for Claude

## Keep the docs in step with the code
Seven Claude Docs describe this app. They must match the code.

| Doc | Update it when you change | Link | Doc id |
|---|---|---|---|
| Trove architecture and system design | Components, data flow, discovery pipeline, AI design | https://claude.ai/artifact/RVqhPmQCGUrnkXX8ZHAcJG | c66229e4-13ac-4e5a-8d68-e96679d04efd |
| How to operate Trove | Commands, settings, screens, user steps | https://claude.ai/artifact/33k9fYwrAzsgXGe5iasgoD | 10945b4b-3edd-45bc-bf0e-8bf5fda100f4 |
| Trove privacy and data handling | What is stored, what goes to Mistral, redaction, consent, deletion | https://claude.ai/artifact/16MJZG41KpDaESFzbmnvQR | 00bf3b17-9ecc-4a1f-8009-bc83459d0b0a |
| Trove testing and accuracy | Tests, test counts, demo data, expected results, known misses | https://claude.ai/artifact/JqGstQPTbZMGrmZh7Uc1gj | 9068d7cb-2dac-42f3-93cc-a424a7b58ae8 |
| Trove security and secrets | Env secrets, .gitignore, sign-in, sessions, rate limits, access rules | https://claude.ai/artifact/NrnaUEZXN62o2n5Hjw1QGW | b10371c7-961c-4a51-a0c0-b538ca9ee45f |
| Trove API reference | Routes, request bodies, responses, errors, fake provider API | https://claude.ai/artifact/J3DfEj5wwMCv8J7KFaHfHA | 89faa574-022f-45da-908c-207b5b87b9d1 |
| Trove decision log | A design decision is made or replaced (add a row at the top) | https://claude.ai/artifact/DaT6nF9S2btcnKL7FDsKXf | 65d94af5-e544-414e-b004-1c56edfb8fca |

- When a change alters behaviour, commands, settings, screens, API, tests, secrets, data handling or architecture, update the affected doc in the same piece of work. Write in ASD-STE100 style for beginners.
- Also update README.md, QUICKSTART.md and docs/README.md if they are affected.
- After the docs are current, run `touch .claude/docs-synced`. The Stop hook in .claude/settings.json compares code file times with this marker.
