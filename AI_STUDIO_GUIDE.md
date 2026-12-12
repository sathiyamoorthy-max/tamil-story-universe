# Original Story Studio

## Draft, narration and review

1. Configure the private model endpoints and set `STUDIO_ENABLED=true` in a staging environment. Leave `STUDIO_PUBLISH_ENABLED` and `STUDIO_AUTO_PUBLISH` off while validating them. Use a real original rights record and install Tamil fonts on the renderer.
2. Open **Owner Control Centre → Original Story Studio**. Enter the stable series title, episode, current original series bible and rights reference. Paste an original script or load UTF-8 TXT for a manual draft. Leave the script blank for a configured AI drafting job. After editing the draft, choose **Queue narration**. To start later episodes, publish or approve the prior chapter as prescribed by the release workflow and preserve its script.
3. Follow `draft`, `queued`, `working`, `needs_revision`, `review`, `failed` and `published`. The worker keeps verified WAV chunks on retries. Script edits create a private revision folder with the old script and artifacts. For a changed provider model, set `STUDIO_TTS_REVISION` and intentionally create a fresh render. Transcript QA and continuity results are shown when providers are configured.
4. Listen to the complete episode privately. Compare character names, tone, pacing, pronouncements and ending against the unchanged script. Inspect every chapter for substantial omissions. When approved, release only via an explicitly enabled owner action or the restricted operator CLI. Publishing indexes the MP3 in the existing local private library. An optional scheduled path retains its separately configured approval and QA gates.

For offline chapter extraction from files already owned or licensed, stage a document in the private Studio volume and run:

```sh
python studio.py queue 'Original series' /data/studio/bible.txt 1 \
  --script /data/studio/chapter.docx --rights-reference 'Owned manuscript TSU-01'
```

TXT uses UTF-8. DOCX extracts body paragraphs. EPUB follows the package spine for internal UTF-8 HTML content. PDFs use Poppler text extraction of up to 200 pages with no OCR. Source documents remain intact. Review chapter boundaries, layout-dependent reading order and any PDF text before narration. No website crawler ships with the candidate.

For a local or reviewed draft MP3, make an AAC M4A companion export without changing the catalogue source:

```sh
python studio.py export-m4a /data/studio/own-EXAMPLE/1
```

Default playback speed in the generated narration is 1.3x. The supported FFmpeg speed range is 0.75x–2x. Stock Tamil narrator and dialogue profiles preserve quoted text. The configured TTS endpoint must return complete, consistent PCM16 WAV. Output work uses a 256 MiB per-job WAV budget. Licensed music can duck underneath speech. MP3 is the publication format. Optional ASR compares full text approximately. Provider settings, SFX and QA options are in [STUDIO.md](STUDIO.md).

| Candidate | Intended use | Actual evidence |
|---|---|---|
| Indic Parler TTS | Default private Tamil stock voices using its documented checkpoint | Adapter present. Apache-2.0 model card reviewed by project. Tamil naturalness, speed, CPU/GPU RAM and inference remain unmeasured in this candidate. |
| IndicF5 | Candidate for explicitly consenting reference voices | Evaluation only. Audit code, model and voice rights separately before implementation. |
| Ollama | Local original drafting and continuity | API adapter present. Model license, quantization, context and resource needs depend on the actual checkpoint. |
| Faster Whisper | Optional private original narration transcription | Adapter and synthetic coverage present. Actual Tamil transcript accuracy and runtime remain unmeasured. |

See the [Indic Parler model card](https://huggingface.co/ai4bharat/indic-parler-tts), [IndicF5](https://github.com/AI4Bharat/IndicF5) and [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

## Cover artwork

Use a rights-cleared photo or illustration directly, or explicitly enable the private Stable Diffusion WebUI API with `STUDIO_IMAGE_ENABLED=true`, `STUDIO_IMAGE_URL`, `STUDIO_IMAGE_MODEL` and optional `STUDIO_IMAGE_TOKEN`. The configured checkpoint identifier and selected model/output license are operator inputs. Install the model only after verifying the checkpoint license. Configure an authorization-protected private endpoint reachable from the Studio service. The adapter validates PNG dimensions and decodability and writes a private rights/model/seed/hash receipt under `licensed_images`. Human review of visual continuity, titles, layout and content is still required.

```sh
python studio_image.py cover-01 /data/studio/cover-prompt.txt \
  --aspect 1:1 --rights-reference 'Approved checkpoint license and original brief' --seed 42
```

## Video export

Provide reviewed PNG/JPEG files and optional UTF-8 SRT under `/data/studio/licensed_images`. Create a scene JSON manifest outside that directory if preferred. Paths listed in the manifest are relative to `licensed_images`.

```json
{
  "rights_reference": "Owned images and original subtitle transcript",
  "scenes": [
    {"image": "opening.png", "end_seconds": 12.5},
    {"image": "cover-01.png"}
  ],
  "subtitles": "episode-1-ta.srt"
}
```

```sh
python studio_video.py own-EXAMPLE 1 /data/studio/scenes.json --aspect 16:9
python studio_video.py own-EXAMPLE 1 /data/studio/scenes.json --aspect 9:16
```

Use the exact series ID from Studio in place of `own-EXAMPLE`. The final scene defaults to the full MP3 duration. The renderer produces H.264/AAC MP4, verifies stream properties and duration, and records file and source hashes. The renderer runs on CPU and uses a bounded scene manifest. It assembles stills with hard scene changes. Caption timings come from the supplied SRT and need human review. Video motion effects, queue-based rendering, timed script-to-caption generation and automatic publishing remain in the backlog. Use explicit authorized vault intake for distribute-ready exports within Telegram size limits.

## Tamil pronunciation and caption drafts

Before starting a fresh render, place optional UTF-8 `pronunciation.json` in the private series directory `STUDIO_ROOT/own-<id>/`. Example:

```json
{"TSU":"டி எஸ் யூ","AI":"ஏ ஐ"}
```

Use exact, case-sensitive words, up to 250 entries and 32 KiB. Each source word has at most 48 characters and each spoken spelling at most 80. No punctuation in rules. A spoken chunk over 300 characters stops rendering. Changes invalidate partial renders. Preserve the old revision and start a fresh render. The script, sound cues, transcript comparison and captions retain the original spelling. Listen for unexpected differences before approval.

New narration writes `draft.srt` beside the MP3. WAV frame counts distribute the final duration across speech chunks. This is approximate timing. Split long cues, verify line breaks and sync by ear, then copy the reviewed SRT into the approved scene assets and reference its basename in the video manifest's `subtitles` field. No automatic distribution occurs.

All publishing paths, including CLI, require `STUDIO_PUBLISH_ENABLED=true`. Configured ASR and enabled continuity checks must pass. Automatic publication also needs its separate flag and series approvals. Keep both publication flags off during evaluation.
