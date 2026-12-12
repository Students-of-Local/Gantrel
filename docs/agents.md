# For agents: quickstart

You are an AI agent setting up Gantrel for a person. Follow these rules and pages in order. Don't guess.

> **Status: planned, not released.** Gantrel has no release yet, so there is nothing to install today. These steps are the target behavior. Each one becomes true only when its test in [TESTING.md](https://github.com/Students-of-Local/Gantrel/blob/main/TESTING.md) passes, and [SUPPORTED.md](https://github.com/Students-of-Local/Gantrel/blob/main/SUPPORTED.md) is the source of truth for what works now. An agent must check SUPPORTED.md first and tell the person plainly if a step isn't supported yet.

## Rules

- Read [SUPPORTED.md](https://github.com/Students-of-Local/Gantrel/blob/main/SUPPORTED.md) first. Only do steps listed as supported. Otherwise tell the person it's not available yet.
- Ask the person before installing anything, before turning on any cloud provider, and before any step that costs money.
- Never print, log or paste API keys. Fonsviva stores provider keys; the person enters them.
- Never enable cloud for UntoCaesar client or volunteer work or for Corunis. Fonsviva blocks it; don't try to work around the block.
- Run every **Check** and compare with the expected output before moving on. Stop and report if a check fails.

## Steps

1. [Install](https://github.com/Students-of-Local/Gantrel/blob/main/docs/setup/install.md)
2. [Connect to Fonsviva](https://github.com/Students-of-Local/Gantrel/blob/main/docs/setup/connect-fonsviva.md)
3. [Select models](https://github.com/Students-of-Local/Gantrel/blob/main/docs/setup/select-models.md)
4. [Add a cloud provider](https://github.com/Students-of-Local/Gantrel/blob/main/docs/setup/add-cloud-provider.md)
5. [Troubleshoot](https://github.com/Students-of-Local/Gantrel/blob/main/docs/setup/troubleshoot.md)

## Shared facts (the same in every repo)

- Fonsviva is the shared local compute layer. Install it once; every app uses it. Repo: [https://github.com/Students-of-Local/Fonsviva](https://github.com/Students-of-Local/Fonsviva). Docs: [https://students-of-local.github.io/Fonsviva/](https://students-of-local.github.io/Fonsviva/).
- Fonsviva runs on its own as a command-line tool (`fonsviva`) plus a web app. Planned default address: `http://127.0.0.1:7341` (web app), `http://127.0.0.1:7341/v1` (OpenAI-compatible API), `http://127.0.0.1:7341` origin (Anthropic-compatible API).
- Users pick models inside each app. Fonsviva downloads, stores and serves them.
- Cloud providers (RunPod and the others in [providers](https://students-of-local.github.io/Fonsviva/providers)) are added, turned on and off, and linked **only in Fonsviva**. Personal use only. UntoCaesar client or volunteer returns and all Corunis work are hard-blocked from cloud. See [cloud rules](https://students-of-local.github.io/Fonsviva/CLOUD).
- Apps never store provider keys or call a cloud provider. They show where each job ran.

## Machine-readable index

[llms.txt](https://github.com/Students-of-Local/Gantrel/blob/main/llms.txt)
