<p align="center">
  <a href="https://12asascoder.github.io/Dehleez/"><img src="docs/dehleez.svg" width="100%" alt="Two green doors open in a carved arch at sunset. Dehleez, a doorkeeper with a red turban, greets a courier, repeats the details and saves a message for the resident."></a>
</p>

<h1 align="center">Dehleez · दहलीज़</h1>

<p align="center">An AI doorkeeper you simply talk to, in English or Hindi. He checks and explains. A person decides.</p>

<p align="center">
  <a href="https://github.com/12asascoder/Dehleez/archive/refs/heads/main.zip"><b>Download Dehleez</b></a> ·
  <a href="https://12asascoder.github.io/Dehleez/">Project page</a> ·
  <a href="https://12asascoder.github.io/Dehleez/#door">Watch a conversation</a>
</p>

There is nothing to type. A visitor speaks, Dehleez listens, answers aloud with his lips moving to each sound, and saves a short message for the resident. Speech recognition, the voice and the language model all run on your own computer. There are no API keys and no paid services.

## Start him

You need a Mac or Linux computer with Python 3.12 or newer, 8 GB of memory and about 5 GB of free space. A GPU helps but is not required.

```bash
./start.sh
```

The first start downloads about 610 MB of speech models. Then open <http://localhost:8000>, allow the microphone and say hello.

[Ollama](https://ollama.com/download) is optional. It runs a small language model (about 3 GB more) that helps with unusual phrasing. Without it, Dehleez understands visitors by rules alone.

```bash
ollama pull qwen3.5:2b
```

## How one turn works

<p align="center"><img src="docs/how-it-works.svg" width="100%" alt="Microphone, Silero VAD, Whisper, rules, Piper, lips. A small language model helps the rules and never decides."></p>

You can interrupt him at any time. He stops and listens.

## The four gates

| Gate | What it does | State |
| --- | --- | --- |
| Front door | Asks who is there and why, repeats it, saves a message, declines sales visits | Working |
| Unknown callers | Takes a message, refuses requests for codes and payments | Being built |
| Vendor screening | Compares a company with a fictional list for a person to review | Being built |
| AI approvals | Holds a mock payment until the resident decides on their own phone | Being built |

Until the resident's phone can be paired, messages are saved but there is no screen to read them on.

## What he never does

- He never says whether anyone is home.
- He never shares a code or password, makes a payment or opens anything. The language model has no tools.
- He never claims that the resident was told when a message was only saved.
- He never keeps audio. Saved messages are deleted after 24 hours.

## Settings and tests

`setup.sh` copies [.env.example](.env.example) to `.env`. Every setting is explained there. Keep Ollama on `127.0.0.1`, because it has no password.

```bash
~/.venvs/dehleez/bin/python -m pytest -q
```

```bash
node tests/mouth.test.mjs
```

On an Apple M3 Pro, replies started a median of 0.7 s after an English speaker stopped and 0.6 s after a Hindi one, and 1.2 to 2.0 s without the GPU. These were measured with synthetic voices. Linux has not been tested yet.

After changing the face, the voice or the door's lines, redraw the pictures and the recorded conversation with `node docs/make-art.mjs`.

## Licences of the parts

| Part | Licence |
| --- | --- |
| Piper (`piper-tts`) | GPL-3.0 |
| Voice `hi_IN-rohan-medium` | IIT Madras voice licence, see its model card |
| Voice `en_GB-northern_english_male-medium`, also heard on the project page | CC BY-SA 4.0 |
| faster-whisper, CTranslate2, Whisper small, Silero VAD, ONNX Runtime, RapidFuzz, FastAPI | MIT |
| Qwen3.5 2B, Gemma 4 E2B | Apache-2.0 |
