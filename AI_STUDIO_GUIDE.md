# Canon and publication checks

A chapter plan may add `species`, `powers` and `costumes` maps alongside characters, locations, factions and rules. A changed power or outfit must use an explicit old/new pair under `changes` such as `{"changes":{"costumes/தாரா":["நீலம்","சிவப்பு"]}}`. New sections are added in memory when opening a previous sealed snapshot. The original approval file remains unchanged. Test fixture 1000 → 1001 verifies continuity across the boundary. Respect the compact facts budget and retain approved snapshots before editorial changes.

Only publish a rights-cleared cover through the owner panel. The server strips original metadata and creates a small thumbnail. [Model review](MODEL_REVIEW.md) and human Tamil listening, pronunciation, originality, image continuity, subtitle and rights checks remain mandatory before real release. Configure `CAMPAIGN_EXPIRIES_JSON` with approved platform names and Unix token-expiry times to warn within seven days and hold expired jobs. No publishing credentials or production inference are enabled here.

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

## December 12 follow-up • separate production workers

Run heavy inference outside the storefront. Studio runs under its own Compose profile and shares the protected catalogue and Studio volume. Limit each orchestration worker with STUDIO_CPU_LIMIT and STUDIO_MEMORY_LIMIT. Provision external model memory separately. Distinct chapter, image and video jobs default to 20 each per India day on a single shared filesystem, with a 512 MiB free-space floor. Configure STUDIO_DAILY_CHAPTER_LIMIT, STUDIO_DAILY_IMAGE_LIMIT, STUDIO_DAILY_VIDEO_LIMIT and STUDIO_MIN_FREE_MB. Retries of an identical job reuse its allocation. These counters do not measure inference tokens or money.

### Original Tamil writing

Use a local Ollama endpoint with OLLAMA_URL and STUDIO_LLM_MODEL. Keep the optional paid provider switch off. The following example proposes a Tamil series outline in a new private JSON file. It makes no catalogue change.

```sh
python story_planner.py brief.txt மர்மம் 8 proposed.json
```

Review the proposed title, bible, named characters, relationships, locations, timeline, history, rules, factions, artifacts and 1–24 chapter plans. Check originality independently. Copy the reviewed bible and one plan into the owner creation form before AI drafting. The first plan includes the facts. Additional arcs can be prepared separately. Scheduled series can provide a plans object keyed by decimal chapter numbers.

Example episode plan for two quoted lines:

```json
{
  "day": 1,
  "characters": {"நிலா":"படகோட்டி, நீலச் சட்டை","முத்து":"ஆசிரியர்"},
  "cast": {"நிலா":"female","முத்து":"male"},
  "narrator":"female",
  "dialogue":[["நிலா","question"],["முத்து","urgent"]],
  "pronunciation":{"TSU":"டி எஸ் யூ"},
  "speed":1.3,
  "plan":"பழைய படகின் உரிமையாளரை நிலா தேடுகிறாள்."
}
```

For a manually edited script use one cue in order per paired English or curly quotation. Omit cues until the quoted passages are known. Supported directions are calm, urgent, question, sad, fear, joy, romantic and action. A provider may interpret them differently. Drafts can be revised. Archive a render and return to draft to change voice without changing the script. Preserve the private revisions folder.

Only sealed approved snapshots carry forward. The next chapter verifies the preceding script and universe, carries forward facts and the latest eight recaps, and rejects backward days and silent fact changes. To advance a character explicitly provide e.g. `{"changes":{"characters/முத்து":["ஆசிரியர்","தலைமையாசிரியர்"]}}`. Use a reviewed summary for the recap or the engine uses the closing passage. Historical chapters from before this feature have no structured snapshot. Seed reviewed facts at the next chapter. Each snapshot has a size limit. Natural-language contradictions still need editorial review and optional model QA.

### Private voice options

- Default remote path uses the configured private TTS endpoint. Verify the Tamil stock speaker names for the specific checkpoint before setting STUDIO_TAMIL_MALE and STUDIO_TAMIL_FEMALE on the voice service. Missing male configuration fails closed. Keep the service private and version the model with STUDIO_TTS_REVISION. The renderer accepts complete PCM16 WAV chunks at a uniform format. Directions and speed are separate. Speed defaults to 1.3 and accepts 0.75–2.
- CPU preview only. In a separate test virtual environment install espeakng-loader==0.2.4 and run `python tests/tamil_voice.py`. For a private preview worker use STUDIO_TTS_ENGINE=espeak and STUDIO_LANGUAGE=ta, hi or en. The standard application image excludes this optional GPL component. CPU preview artifacts cannot be published. The QA fixture uses synthetic backing tones and repeated Tamil sentences.
- Custom voices are pre-authorized profiles on a separate private provider. No sample extraction or training is implemented. A cast entry such as custom-actor1 requires STUDIO_CUSTOM_ENABLED, a private HTTPS STUDIO_CUSTOM_URL, STUDIO_CUSTOM_TOKEN of at least 32 characters and a protected STUDIO_CONSENT_REGISTRY JSON file. Map the profile ID to owner, consent_reference, model_revision, expires (Unix seconds), approved true, revoked false and commercial_narration true. A human must verify ownership, permitted uses and consent evidence. The endpoint receives text, voice and emotion and returns WAV. Keep the same registry available to any reviewing service. The application checks expiry, revocation and consent fingerprint before release. Revoke access at the provider too. Previously distributed works require a separate takedown.

### Books, scenes and clips

```sh
python universe.py 'மணல் கடிகாரம்' bible.txt book.docx --rights 'owned manuscript'
python storyboard.py own-0123456789abcdef0123 1 scenes.json
python studio_video.py own-0123456789abcdef0123 1 scenes.json --aspect 9:16 --clip 0 30
```

The book importer accepts the existing TXT, DOCX, EPUB and text PDF formats. Use standalone headings Chapter 1, அத்தியாயம் ௧ or பாகம் 2. Check section boundaries and remove prefaces before importing. Each chapter becomes a draft and must satisfy size and word limits. Existing episodes are never overwritten. Queue narration after editorial review. Review and seal the previous chapter first. The existing Studio publishes approved audio to the private local library. Publishing Studio video to Telegram still requires the authorized delivery flow.

Use STUDIO_STORYBOARDS_ENABLED for worker polling. An illustration manifest uses operation illustrate, aspect, style, rights_reference and scenes containing name, characters and direction. The prompt incorporates the recorded visual description and a stable style/character seed. Inspect every resulting PNG. Consistent identity is not guaranteed. Failed illustration submissions are held for inspection before another attempt.

A render manifest can use the following structure. Put the reviewed assets in the licensed_images folder. The clip must fit within the final duration.

```json
{"operation":"render","aspect":"9:16","rights_reference":"original assets","images_reviewed":true,
 "scenes":[{"image":"harbour.png","motion":"push","end_seconds":12},{"image":"shore.png","motion":"pull"}],
 "subtitles":"reviewed.srt","clip":[0,20]}
```

Use 16:9 without clip for full landscape output. Motion options are still, push and pull. These are camera moves over stills. Cached scene segments are SHA-checked on reuse. After changes, review timing and available disk before rendering again. Aligned.srt (actual filename `aligned.srt`) uses ASR segment timestamps when available. Correct transcription, Tamil line breaks and sync before using it. The draft timing fallback uses WAV lengths. Inspect short clips before any promotional scheduling. No automatic public posting.
