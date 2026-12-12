# Model and tool evaluation • 2026-12-12

Observed environment: x86-64, three CPU threads available, 8 GiB cgroup limit, no NVIDIA device. Do not assume Oracle performance from these tests. Project documentation and commit history were checked through the upstream repositories linked below. Code licences, checkpoint terms, training-data permissions and commercial voice rights require separate checks.

| Component | Evidence and decision |
|---|---|
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng/commit/5790a03d44774e3dcc7f6c4bff81ed2e663cece4) | GPL v3 or later. Ran real local Tamil text synthesis with the 0.2.4 loader and male/female variants. Fast CPU preview with explicit speech rate and pitch. No claim of human-quality delivery. Keep separate from the base image. |
| [Piper](https://github.com/OHF-Voice/piper1-gpl/commit/f75591b90419460f8ae6414389ebe313b6cfbe73) | Active GPL engine, candidate for low-cost CPU inference. No commercially verified Tamil voice package was identified in this environment. |
| [IndicF5](https://github.com/AI4Bharat/IndicF5/commit/13f7c4d627cc10111aea8fe9c0039462cacacdc7) | Upstream documents Tamil and reference-conditioned speech. No consented recording, approved model bundle or production permissions provided. Use only after explicit consent and review. |
| [Indic Parler](https://huggingface.co/ai4bharat/indic-parler-tts) | Existing optional service. Model card retrieval returned HTTP 403 in this environment. Cannot certify speaker list or commercial terms. Require a licensed checkpoint and private model host before natural listening tests. |
| [Qwen3](https://github.com/QwenLM/Qwen3/commit/7a2f61ffc7a20d47efcd2bf97f6f2bf52729042e) and [llama.cpp](https://github.com/ggml-org/llama.cpp/commit/a48159cd9903ccaaa585f393ec086a0a921d89b5) | Qwen3 project describes Apache 2.0 open weights including smaller models. Evaluate a quantized model through the existing Ollama integration first. Measure Tamil coherence, names and long-context loss on owned material. No local LLM weights available. |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper/commit/6cb639e70786aea42b9233006ae60eaf07190bdb) | Existing optional speech QA service. CPU int8 or separate GPU worker. Segment timestamp conversion tested locally. A real Tamil ASR model run and word-level alignment remain open. |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI/commit/35415aed11de69d5aee991790e29648e3dabfacd) and Stable Diffusion WebUI | Evaluated workflow option. The implemented provider is the WebUI txt2img API. No licensed checkpoint installed. PNG validation used an FFmpeg fixture. Review checkpoint and character rights before inference. |
| [Telegram Bot API](https://github.com/tdlib/telegram-bot-api/commit/5df614c91dab8662cfbb24a501ec89949fdcfebb) and [FFmpeg](https://ffmpeg.org/) | Official local API supports absolute paths and uploads up to 2000 MB. Local ranges and real MP4 decoding were tested with a simulated getFile response. Audit the target FFmpeg build, codecs and redistribution terms before shipping. |

## Acceptance trial

Use two licensed voices, a native Tamil reviewer and an owned chapter containing names, numbers, English words, dialogue and pauses. Compare at 1.0 and 1.3 speed. Record source and model revision, runtime, peak memory, character consistency, missing sentences, pronunciation corrections and listener approval. Check a second episode for continuity. Use provider-reported costs when available. Do not assign zero cost to unmeasured work.
