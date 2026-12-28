<p align="center">
  <a href="https://12asascoder.github.io/Dehleez/"><img src="docs/dehleez.svg" width="100%" alt="Two green doors open in a carved arch at sunset. Dehleez, a doorkeeper with a red turban, greets a courier, repeats the details, asks the resident and passes on the answer."></a>
</p>

<h1 align="center">Dehleez · दहलीज़</h1>

<p align="center">An AI doorkeeper you simply talk to, in English or Hindi. He checks and explains. A person decides.</p>

<p align="center">
  <a href="mailto:arnavpuggal21@gmail.com?subject=Access%20to%20Dehleez&amp;body=Hello%20Arnav%2C%0D%0A%0D%0AI%20would%20like%20to%20use%20Dehleez.%0D%0A%0D%0AMy%20name%3A%0D%0AWhere%20I%20would%20use%20it%20%28home%2C%20office%2C%20building%29%3A%0D%0ALanguage%20%28English%20or%20Hindi%29%3A%0D%0A"><b>Request access</b></a> ·
  <a href="https://12asascoder.github.io/Dehleez/">Project page</a> ·
  <a href="https://12asascoder.github.io/Dehleez/#door"><b>Try the demo</b></a>
</p>

There is nothing to type. A visitor speaks, Dehleez listens, answers aloud with his lips moving to each sound, and passes a short summary to the resident's phone. Speech recognition, the voice and the language model all run on your own computer. There are no API keys and no paid services.

## Start him

You need a Mac or Linux computer with Python 3.12 or newer, 8 GB of memory and about 5 GB of free space. A GPU helps but is not required.

```bash
./start.sh
```

The first start downloads about 1 GB of speech models. Then open <http://localhost:8000>, allow the microphone and say hello.

[Ollama](https://ollama.com/download) is optional. It runs a small language model (about 3 GB more) that helps with unusual phrasing. Without it, Dehleez understands visitors by rules alone.

```bash
ollama pull qwen3.5:2b
```

## How one turn works

<p align="center"><img src="docs/how-it-works.svg" width="100%" alt="Microphone, Silero VAD, Whisper, rules, Supertonic, lips. A small language model helps the rules and never decides."></p>

You can interrupt him at any time. He stops and listens.

## The four gates

| Gate | What it does |
| --- | --- |
| Front door | Asks who is there and why, repeats it, alerts the resident and speaks the answer. Declines sales visits. |
| Unknown callers | Takes a name, a reason, urgency and a number. Ends the conversation when somebody wants a code, a password or money. |
| Vendor screening | Compares a company and its owners with 30 invented names. A person reviews every possible match. |
| AI approvals | Holds a mock payment until the resident taps a decision on a paired phone. No real money moves. |

An unknown caller opens a web link, not a phone line. The resident makes the link on the paired phone. It works for 24 hours and opens only that gate.

A payment is approved only by a tap. Speech, the visitor's screen and the language model cannot do it. Changing any detail cancels the request, and it expires after two minutes.

## Pair your phone

The phone must be able to reach Dehleez, so first give him an [HTTPS address](#give-him-an-address).

1. Find `RESIDENT_PASSWORD` in the `.env` file. `setup.sh` made it up for you.
2. On the screen at the door, open **Resident phone** at the bottom of the page and enter the password.
3. Scan the code with your phone. Check that both show the same four digits, then confirm on the screen at the door.
4. Keep the page open on the phone. Alerts arrive while it is on screen. Anything that comes while it is closed waits there for you.

There are no push notifications. If your phone does not show an alert within two seconds, Dehleez tells the visitor that the message was saved, not that you were told.

## What he never does

- He never says whether anyone is home.
- He never shares a code or password, makes a payment or opens anything. The language model has no tools.
- He never claims that the resident was told when a message was only saved.
- He never calls a company sanctioned or cleared. The list is invented and proves nothing.
- He never keeps audio. Saved messages are deleted after 24 hours.

## Settings and tests

`setup.sh` copies [.env.example](.env.example) to `.env`. Every setting is explained there. Keep Ollama on `127.0.0.1`, because it has no password.

```bash
~/.venvs/dehleez/bin/python -m pytest -q
```

```bash
node tests/mouth.test.mjs
```

## Give him an address

Browsers allow the microphone only on `localhost` or over HTTPS. Two ways to get HTTPS:

### From your own computer, with a tunnel

This costs nothing beyond your electricity. Install [cloudflared](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), then run:

```bash
cloudflared tunnel --url http://localhost:8000
```

It prints an address such as `https://some-words.trycloudflare.com`. Put it in `.env`, then restart Dehleez:

```
ALLOWED_ORIGINS=https://some-words.trycloudflare.com
```

A new address can take 5 to 10 minutes to open, so wait for it instead of starting again. The address changes every time, has no uptime promise and is meant for testing. For a lasting address, use a named tunnel with your own domain. Audio is encrypted on the way, but it passes through Cloudflare, which could read it.

### On a Linux server

You need a server with 8 GB of memory, and a domain name. These steps are for Ubuntu 24.04. They have not been run on a real server yet.

1. Point an `A` record of your domain at the server's IP address.
2. Install [Caddy](https://caddyserver.com/docs/install) and, if you want the language model, [Ollama](https://ollama.com/download/linux). Then create a user and fetch the code:

```bash
sudo apt install -y git curl python3-venv
```

```bash
sudo useradd --create-home --shell /bin/bash dehleez
```

```bash
sudo git clone https://github.com/12asascoder/Dehleez /opt/dehleez
```

```bash
sudo chown -R dehleez: /opt/dehleez
```

3. Download the speech models and, optionally, the language model:

```bash
sudo -u dehleez -H bash -c 'cd /opt/dehleez && ./setup.sh'
```

```bash
ollama pull qwen3.5:2b
```

4. In `/opt/dehleez/.env`, set `ALLOWED_ORIGINS=https://your.domain`. In `/opt/dehleez/Caddyfile`, replace `door.example.com` with your domain.
5. Open only SSH and the web ports. Ports 8000 and 11434 stay closed:

```bash
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
```

6. Start both services. This replaces Caddy's current configuration, so merge the file by hand if Caddy already serves other sites:

```bash
sudo cp /opt/dehleez/Caddyfile /etc/caddy/Caddyfile && sudo systemctl reload caddy
```

```bash
sudo cp /opt/dehleez/dehleez.service /etc/systemd/system/ && sudo systemctl enable --now dehleez
```

7. Check it. `/health` should show that listening and the voice is ready:

```bash
curl https://your.domain/health
```

Logs are in `journalctl -u dehleez`. They hold timings, never words.

### What a server costs

Prices were read on the providers' own pages on 28 December 2026, before tax. Check them again before you order.

| Server with 8 GB of memory | Per month |
| --- | --- |
| [Hetzner CX33](https://www.hetzner.com/cloud/cost-optimized), 4 shared CPUs, Europe | €8.99, marked unavailable that day |
| [Hetzner CPX32](https://www.hetzner.com/cloud/regular-performance/), 4 shared CPUs | from €30.49 in Europe, €49.49 in Singapore, marked unavailable that day |
| [DigitalOcean Basic](https://www.digitalocean.com/pricing/droplets), 4 shared CPUs | $48 |

A server without a GPU answers more slowly than a recent Mac.

## Browsers and limits

- He has been tried in Chromium on a Mac, with synthetic voices. Safari, Firefox, iPhone and Android have not been tested.
- Names are often misheard, so he repeats them. In our test "Nivaara Exports" became "Never Exports". It still matched, but a badly misheard name can miss the list.
- Fraud is recognised from words and phrases. An unusual request can get past them, but he has no code or money to give.
- He runs as a single process with up to 20 conversations. Few computers can answer that many at the same moment.
- On loud speakers he may hear himself. Raise the `BARGE_IN` values in `.env`.

## Try it with people

- [A 15-minute test script](docs/test-script.md) for two devices, a blocked microphone and an unreachable resident
- [A sheet for watching a first-time visitor](docs/user-test.md), without coaching them

## Speed

On an Apple M3 Pro, replies started a median of 0.7 s after an English speaker stopped and 0.6 s after a Hindi one, with fixed lines prepared in advance. A sentence that contains a visitor's name is made on the spot and took 1.5 s. Computers without a GPU are slower and have not been measured with this voice. The first start spends a few minutes preparing his lines, and replies are slower until it finishes. These were measured with synthetic voices. The delay includes the 0.6 s of silence that tells him you have finished.

After changing the face, the voice or the door's lines, redraw the pictures with `node docs/make-art.mjs` and record the demo on the project page again with `python docs/make-demo.py`. Both need a Mac.

## Licences of the parts

| Part | Licence |
| --- | --- |
| Supertonic 3, voice `M1`, for both languages. Also heard on the project page | OpenRAIL-M: free to use, but not to deceive or harm people. Its [terms](https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE) apply to you too |
| Piper (`piper-tts`), which times the lips and is never heard | GPL-3.0 |
| Piper voices `hi_IN-rohan-medium` and `en_GB-northern_english_male-medium`, for the same purpose | See their model cards |
| faster-whisper, CTranslate2, Whisper small, Silero VAD, ONNX Runtime, RapidFuzz, FastAPI | MIT |
| Segno (QR codes) | BSD-3-Clause |
| Qwen3.5 2B, Gemma 4 E2B | Apache-2.0 |
