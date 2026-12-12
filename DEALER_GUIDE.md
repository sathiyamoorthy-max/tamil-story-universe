# அங்கீகரிக்கப்பட்ட தரகர் இணைப்பு

**Owner Control Centre → தரகர் மையம் / Dealer centre**. Telegram வழியாக owner ID-யில் நுழையவும். மற்ற பணியாளர்களுக்கோ வாடிக்கையாளர்களுக்கோ இந்த வசதி கிடைக்காது. Website வழியாக owner எண்ணைப் பயன்படுத்தினாலும் அனுமதி கிடைக்காது.

1. முதலில் எழுத்துப்பூர்வ உரிமையைக் கவனியுங்கள். கதையைப் பார்க்க அனுமதி இருந்தால் மட்டும் மறுவிநியோகிக்க முடியாது. மொழி, பதிப்பு, வழிமுறை, சேமிப்பு மற்றும் ஒளிபரப்பு உரிமைகளுக்கான பதிவைத் தனியே வைக்கவும். ஒப்பந்த எண்ணை மட்டும் இங்கே தரவும்.
2. Series-இல் நிலையான Story ID-யைத் தேர்ந்தெடுக்கவும். புதிய பதிப்பு அல்லது மொழிக்கு வேறு ID திறக்கவும். உரிமை, தனிப்பட்ட Telegram சேமிப்பு மற்றும் source alias சரிபார்ப்பை [சேமிப்பு வழிகாட்டி](TELEGRAM_VAULT.md) படி முடிக்கவும். Source channel-க்கு bot admin அனுமதி தேவை. Vault வேறு சேனல்.
3. புதிய மாதச் சேனலில் அதே dealer ID மற்றும் பெயர், புதிய சேனல் எண், தொடக்கம், முடிவு, முன்னுரிமை, நம்பகத்தன்மை மற்றும் சரிபார்ப்பு இடைவெளி தரவும். நேரங்கள் உங்கள் சாதன நேரத்தில் உள்ளிடப்படும். காலாவதிக்கு 72 மணி நேரத்திற்கு முன்பும் முடியும் போதும் எச்சரிக்கை பதியப்படும். முந்தைய சேனலை அழிக்க வேண்டாம்.
4. கதை இணைப்பில் தரகரின் உறுதியான provider ID-யை சரியான Story ID, மொழி, பதிப்புடன் ஒருமுறை பொருத்தவும். ஒரே தலைப்பால் மட்டும் இரண்டு கதைகள் இணைக்கப்படாது. மாறுபட்ட எண்கள், legacy பிழைகள் அல்லது வேறு பதிப்புகள் இருந்தால் பட்டியலை ஏற்க வேண்டாம்.
5. முழுப் பட்டியலை மட்டும் ஏற்றவும். கீழே உள்ள மாதிரியில் source, நேரம், வரிசை மற்றும் தரவு அனைத்தையும் மாற்ற வேண்டும். வார்த்தைகள், படங்கள், செய்திகளின் எண்ணிக்கை episode எண்ணிக்கையாக எடுத்துக்கொள்ளப்படாது. தமிழ் caption உதாரணம் `காற்று அத்தியாயம் 105`.
6. விடுபட்ட அத்தியாயங்களில் ID, audio அல்லது video, தொடக்கம், முடிவு கொடுத்து ஒப்பிடவும். ஒரு முறைக்கு அதிகபட்சம் 1,000 எண்கள். `stored` மறைக்கப்பட்டவை உட்பட ஏற்கெனவே உள்ள எண்கள். `missing` இப்போது உரிமையுள்ள மூலத்தில் முழுமையாகக் கிடைக்கும் தேவைப்பட்ட எண்கள். `unavailable` என்பது தேர்ந்தெடுத்த வரம்பில் இருப்பு உறுதியாகாத எண்கள். அவை உண்மையில் வெளியானதாகக் கருத வேண்டாம்.
7. `conflict`, `incomplete`, `release_review` நிலைகளுக்கு மூல ஆதாரத்தைச் சரிபார்க்கவும். Source-இல் இருந்து வந்த எண்ணுக்கு advance வெளியீடு இருந்தால் முதலில் **Set advance window** பகுதியில் வழக்கமான வெளியீட்டு நேரத்தைப் பதிவு செய்யவும். வெளியிட்ட உள்ளடக்கத்திற்கு பின்னர் கட்டுப்பாடு சேர்க்க இயலாது.
8. சந்தா காலாவதி புதிய பெறுதலை நிறுத்தும். ஏற்கெனவே சட்டப்படி சேமித்த episode நீக்கப்படாது. உரிமை திரும்பப் பெறப்பட்டால் உடனே உரிய episode-ஐ மறைக்கவும் அல்லது series licence/playback-ஐ நிறுத்தவும். ஒப்பந்தப்படி takedown நடைமுறையைத் தனியே முடிக்கவும். புதிய வரவை மட்டும் நிறுத்துவதால் பழைய உள்ளடக்கத்திற்கான அணுகல் மாறாது.

## Data contract

Use an authorized full replacement per channel. The owner form is bounded by the normal 16 KiB request limit. Only publishers with written approval may submit automatic signed snapshots. Give each channel a different high-entropy key, at least 32 characters, independent of the media bridge key. The optional worker input is a read-only directory. A provider writes a regular file elsewhere and atomically renames it to `<chat>.json`. Neither the website nor the Mini App accepts account sessions, SMS codes or provider login credentials.

```json
{
  "source": "-10012345",
  "sequence": 8,
  "created": 1797000000,
  "authorized": true,
  "protected": false,
  "items": [
    {"provider_id":"NOVEL-45","language":"ta","edition":"full","kind":"audio","release":"regular","episodes":"101-105,108","quality":85,"complete":true},
    {"provider_id":"NOVEL-45","language":"ta","edition":"full","kind":"video","release":"advance","episodes":"109","quality":75,"complete":true}
  ]
}
```

- Replace `created` with the current Unix timestamp. Increase `sequence` for every snapshot. Supply each format/episode once. Use lowercase language and edition values matching the confirmed mapping. The optional `sha256` field on an item maps decimal episode strings to lowercase 64-hex content hashes. Use it wherever possible. Titles, poster rights and descriptions require separate owner review. An empty authorized item list withdraws future offerings from that source.
- For automatic drops add `signature` as hex HMAC-SHA256 of `source_trust.canonical(doc)` using the UTF-8 key. This uses sorted compact JSON, UTF-8, unescaped Unicode and omits the top-level signature. Reject snapshots older than seven days or more than five minutes ahead, cross-source substitution, repeated/decreasing sequence on import, mixed editions, duplicated numbers and oversized input. Maximum 256 KiB, 500 rows and 10,000 slots. A previously accepted unchanged sequence in the drop folder is ignored. Listing validity remains bounded by the channel contract. Signatures authenticate the key holder. They do not prove distribution rights.
- Set `DEALER_SYNC_ENABLED=true`, `DEALER_ROOT` and `DEALER_KEYS_JSON` only on the approved worker. Use a read-only bind mount for that folder and a private worker-only environment file outside Git. No automatic feed in lightweight Oracle staging. Its manual registration, snapshots and authorized channel updates work independently. `INTEGRATION_ALERTS_ENABLED=true` sends owner notices once per recorded alert. The dashboard is authoritative if delivery is uncertain.
- Daily manual catalogue work is unnecessary with an approved signed feed. Every cycle considers at most ten due channels. Per-source polling is 300–604800 seconds. Invalid signatures pause the affected channel. Repeated malformed feeds pause after four failures. Investigate, correct the feed or key and explicitly reactivate an authorized channel. Revoked channels cannot be reopened. Register a new monthly channel instead.
- Ranking uses completeness, reported quality, owner priority, owner reliability and a deterministic channel ID tie break. Compare both formats independently. In the 101–105 plus 103–110 example, with 1–104 stored, 105–110 are needed. If 102 is absent locally, that gap also appears. Conflicting known digests or release classes require review. A SHA-256 or decoding failure cannot publish media. Unknown quality is not inferred from filenames.
- Bot File Copy and Save Pro are **provider labels** for the same authorized channel/export contract. No direct invocation of the original bots is implemented. The provider must deliver an allowed channel post or an agreed export. A listing alone cannot create a Telegram file ID. Existing signed export handling under `delivery.py` needs a dedicated vault and the separate private export mount. Never enable it on this shared host for a permanent library. Use a disposable, approved, capacity-bounded processing host if needed.
- New posts wait before download if the listing is missing or a better authorized source is selected. A changed snapshot or selection can wake these persisted posts. The worker revisits at most 25 due posts at a time. Cancelling a waiting post is final. A failure after a copy starts keeps its reservation. Verify the received archive post and digest in Import queue before reconciliation. Never repost an uncertain export. No background search of Telegram history takes place.

See [owner guide](OWNER_GUIDE.md), [payments](MANUAL_UPI.md), [software monitoring](UPSTREAM_AUDIT.md) and [release checks](ORACLE_STAGING.md).
