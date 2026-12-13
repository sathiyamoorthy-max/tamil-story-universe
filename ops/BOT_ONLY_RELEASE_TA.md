# Oracle · அதே Telegram bot-இல் நேரடிச் சோதனை

[பயன்பாட்டு வழிகாட்டி](https://github.com/sathiyamoorthy-max/tamil-story-universe/blob/357db3b2550a9834987d034855a5f6c84e690359/NATIVE_ROLLOUT_TA.md) · [PR #2 SSH கட்டளை](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2)

| பகுதி | சரிபார்க்கப்படும் பதிப்பு |
|---|---|
| தற்போதைய production | `8a911a6e92a001fa4c38d9ded32b5727a5685b61` |
| புதிய செயலி | `357db3b2550a9834987d034855a5f6c84e690359` |
| ஏற்கெனவே உள்ள ARM64 image | `tsu-candidate:c7dff70` |
| முறை | `bot-only` |
| கணக்கு | @TamilStoryUniversebot |
| உள்ளூர் health | `127.0.0.1:8091/health` |

ஒரே bot, அதே .env, owner ID, database, Docker volumes தொடரும். இணைய domain, Mini App, webhook, புதிய NGINX configuration அல்லது இரண்டாவது bot தேவையில்லை. Telegram Cloud API-யிலிருந்து புதிய பெரிய கோப்புகளைப் பதிவிறக்குவதற்கான வரம்பு மாறாது.

## SSH நடைமுறை

1. Oracle-இல் தற்போதைய TSU-ஐ இயக்கும் Docker user-ஆக Bash-இல் [PR #2](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2) மேல் உள்ள ஒரே கட்டளையை இயக்கவும். இயல்பான அடைவு `$HOME/tamil-story-universe`. வேறு அடைவாக இருந்தால் `TSU_DEPLOY_ROOT` தற்போதைய Compose project-ஐக் குறிக்க வேண்டும். கருவி private GitHub read access மற்றும் locally trusted SSH host key-ஐப் பயன்படுத்தும். தற்போதைய branch, .env மற்றும் இயங்கும் containers-ஐ installer மாற்றாது.
2. `next bot-only` தற்போதைய `tsu-candidate:c7dff70` image-ஐ சரிபார்த்து அதில் மாற்றப்பட்ட Python கோப்புகளை மட்டும் Git object-களிலிருந்து சேர்க்கும். `tsu-candidate:357db3b` ஏற்கெனவே இருந்தால் அதைச் சரிபார்த்து பயன்படுத்தும். Docker build context-இல் .env இல்லை. Network download, package installation, compiler, புதிய base image எதுவும் இல்லை.
   - ஏற்கெனவே private vault இருந்தால் அதைப் பயன்படுத்தும். இல்லாவிட்டால் உங்களுக்குச் சொந்தமான private channel-இல் தற்போதைய bot-ஐ post அனுமதியுடன் admin ஆக்கி அதன் `-100…` ID மட்டும் கொடுக்கவும். Public username அல்லது discussion link கூடாது. Bot-ன் `getChat` மற்றும் `getChatMember` தகவல் மட்டும் சரிபார்க்கப்படும். புதிய ID அதே Docker user-ன் தனிப்பட்ட `vault.json` கோப்பில் மட்டும் சேமிக்கப்படும். Enter அழுத்தினால் vault இல்லாத menu trial மட்டும். Vault இல்லாமல் வெளியீட்டு ஒப்புதல் கிடையாது.
   - உண்மையான `.env` மாறாது. Candidate-இல் Telegram முதன்மைச் சேமிப்பாக இருக்கும். Playback cache அதிகபட்சம் 256 MiB, 16 கோப்புகள், 30 நிமிடங்கள். ஏற்கெனவே குறைவாக இருந்தால் அதுவே தொடரும். குறைந்தது 2 GiB disk reserve. Studio, local imports மற்றும் bridge முடக்கப்படும். Production-க்கு அனுமதி கிடைத்தால் மட்டும் bot 768 MiB, worker 1280 MiB, catalogue 1024 MiB வரம்புகள் அமலும். இதே ID மற்றும் policy புதிய சான்றுடன் இணைக்கப்படும். முந்தைய உள்ளூர் media அழிக்கப்படாது.
3. அசல் 3 services மட்டும் அதே volume-ஐப் பயன்படுத்துவதை உறுதி செய்யவும். குறைந்தது 2 GiB கிடைக்கும் RAM, /data-இல் 8 GiB காலியிடம், private backup-க்கு 2 GiB மற்றும் database + WAL 320 MiB-க்குள் தேவை. அசல் bot identity, webhook இல்லாமை, payment switches, owner, Git மற்றும் பழைய / புதிய image உள்ளடக்கம் சரிபார்க்கப்படும். மற்ற host-இல் இதே token-க்கு poller, cron அல்லது updater இல்லை என்பதைப் பொறுப்பாளர் உறுதிப்படுத்த வேண்டும். `tamil-story-update.timer` செயல்பட்டால் HOLD.
4. இந்த நேரத்தில் சேவை இன்னும் இயங்கும். Offline recovery வரியைச் சேமிக்கவும். சமீபத்திய encrypted off-host backup-இல் database, .env மற்றும் தனிப்பட்ட உள்ளூர் கோப்புகளைச் சரிபார்த்து தனி இடத்தில் மீட்டிருக்க வேண்டும். நிலுவையிலுள்ள imports, grants, deliveries மற்றும் payment updates முடிந்திருக்க வேண்டும். அறிவித்த maintenance நேரத்தில் மட்டும் திரையில் கேட்கப்படும் `WINDOW` மற்றும் முழு SHA-ஐ உறுதிப்படுத்தவும். மற்ற நேரத்தில் Enter அழுத்தினால் downtime தொடங்காது.
5. பழைய bot → worker → catalogue நிறுத்தப்படும். WAL உட்பட சரிபார்க்கப்பட்ட காப்புநகல் `~/.local/state/tsu-same-bot` அடைவில் பயனருக்கு மட்டும் படிக்கக்கூடிய கோப்பாக இருக்கும். இது local plaintext நகல். நீண்டகால பாதுகாப்புக்கு encrypted backup வைத்திருக்க வேண்டும். அசல் volume read-only. சோதனை நகல் மட்டும் RAM-இல் எழுதப்படும். தற்காலிக வரம்பு 0.75 CPU, 1 GiB RAM, 640 MiB tmpfs. சோதனை 8 நிமிடங்களுக்குள் முடியும். Backup, நிறுத்தம் மற்றும் மீட்புக்கு கூடுதல் நேரம் ஒதுக்கவும்.

## சேவையை நிறுத்துவதற்கு முன்

- `next` முறை சேவை health மற்றும் இரண்டு polling heartbeat-களைப் பார்க்கும். முந்தைய `c7dff70` receipt கிடைத்தால் `e8f4ff6` controller fingerprint, SHA, சேவைகளின் IDs, volume, config, session, மீட்ட நிலை, முடிவுச் சான்று மற்றும் database digest ஆகியவற்றைச் சரிபார்க்கும். முந்தைய வெற்றிகரமான stopped snapshot தொடக்கச் சோதனைக்கான தரவு மட்டுமே. பழைய சான்று புதிய சோதனை அல்லது வெளியீட்டு அனுமதி அளிக்காது. பழைய receipt தனியாகப் பாதுகாக்கப்படும். சரியான புதிய சான்றும் அதே அமைப்பும் ஏற்கெனவே இருந்தால் 24 மணி நேரத்திற்குள் மீண்டும் downtime கோரப்படாது.


முந்தைய `18144ab` controller-இல் `Trial ended early` என்பது பொதுவான செய்தி. மீட்புக்குப் பிறகு queue காலியாக இருந்ததால் மட்டும் trial தொடங்கிய நேரத்திலும் காலியாக இருந்ததென்று தெரியாது. பழைய container-இன் சான்று இல்லாமல் காரணத்தைத் தீர்மானிக்க முடியாது.

- `window bot-only` தானாகவே `diagnose bot-only` சோதனையை முதலில் நடத்தும். இயக்கிய அதே Docker user-இன் `~/.local/state/tsu-same-bot` அடைவில் இந்தப் பயன்பாடு, image, volume, பதிப்புகள் மற்றும் profile-க்குப் பொருந்தும் முந்தைய `*-restored.json` பதிவும் அதன் stopped snapshot, SHA-256 பதிவும் தேவை. SQLite integrity, foreign keys, தேவையான tables, முடிவுறாத பரிமாற்றங்கள், கோப்பு உரிமைகள் மற்றும் digest சரிபார்க்கப்படும். பாதுகாப்புச் சோதனை தோல்வியடைந்தால் நிறுத்தவும். கோப்புகளை ஊகித்துப் பெயர் மாற்றவோ journal உருவாக்கவோ வேண்டாம்.
- சோதனை container-க்கு production volume தொடர்போ வெளியே திறந்த port-ஓ கிடையாது. நகல் stdin வழியாக tmpfs-க்கு வரும். உள்ளேயும் SHA-256 சரிபார்க்கப்படும். அதே image ID, user 10001, read-only root, network, CPU, RAM, tmpfs, கட்டுப்படுத்தப்பட்ட configuration பயன்படுத்தப்படும். database தொடக்கம், imports, owner, Bot-only, HTTP listener, உள்ளூர் `/health`, SQLite வாசிப்பு, மாதிரி polling மற்றும் owner menu சரிபார்க்கப்படும்.
- வெளியே Telegram-க்கு `getMe` மற்றும் `getWebhookInfo` மட்டும் அனுமதி. மாதிரி menu பதில்கள் உள்ளூரிலேயே முடியும். உண்மையான `getUpdates`, offset மாற்றம், Telegram அனுப்புதல், webhook மாற்றம் அல்லது live receipt உருவாக்கம் கிடையாது. ஏற்கெனவே இயங்கும் அசல் poller தொடர்ந்து செயல்படும்.
- `Diagnostic passed` பிறகே `WINDOW` அனுமதி கேட்கப்படும். முன்சோதனை மட்டும் வேண்டுமானால் Enter அழுத்தவும். `Cancelled before downtime` எதிர்பார்க்கப்படும். பராமரிப்பு நேரத்தில் அனுமதித்த பிறகு நிறுத்தத்திற்கு முன்பும், புதிய cold snapshot எடுத்துப் பழைய poller நின்ற பிறகு trial-இலும் webhook மற்றும் pending updates மீண்டும் சரிபார்க்கப்படும். நேரடிச் சோதனைக்கு முந்தைய பழைய நகல் பயன்படுத்தப்படாது.

## HOLD வந்தால்

`TSU evidence` வரியையும் `~/.local/state/tsu-same-bot/*-diagnostic-evidence.json` அல்லது `*-window-evidence.json` கோப்பையும் பார்க்கவும். நேரம் Unix seconds. `controller` என்பது இயங்கிய இரண்டு Python கோப்புகளின் SHA-256. `source` மற்றும் `line` அந்த controller அல்லது application பதிப்பின் கோப்பைக் குறிக்கும். Docker-இல் `python -c` மூலம் இயக்கப்படும் நிரலுக்கு `window.py` என்று காட்டப்படும். `controller_error` வெளிப்புற நிரலின் பிழை. `null` என்பது விவரம் கிடைக்கவில்லை. அடையாளம் தெரியாத exception வகை `OtherError` ஆகும். கோப்பின் அனுமதி `0600`. தகவலைச் சேமிக்க முடியாவிட்டால் trial container நீக்கப்படாது.

| நிலை | செய்ய வேண்டியது |
|---|---|
| `host-snapshot`, `snapshot-digest`, `sqlite-check` | அசல் பயனர், சரியான restored journal, digest மற்றும் நகலின் நிலையை உள்ளூரில் சரிபார்க்கவும். Live DB மேல் நகலை எழுத வேண்டாம். |
| `imports`, `owner-config`, `app-start`, `bind`, `health` | பதிவான source line, image மற்றும் runtime அமைப்பைப் பார்க்கவும். NGINX மாற்றம் தேவையில்லை. |
| `get-me`, `account`, `webhook` | Telegram இணைப்பு, அடையாளம் மற்றும் webhook நிலையைச் சரிபார்க்கவும். தானாக webhook நீக்கப்படாது. |
| `pending-updates`, `validate-owner`, `native-step` | சோதனை ஏற்காத update-ஐ அசல் poller கையாள விடவும். Queue-ஐக் காலி செய்யும் அழைப்புகள், கைமுறை `getUpdates` அல்லது offset மாற்றம் வேண்டாம். |
| `http=409` அல்லது `conflict` | போட்டி poller-ஐக் கண்டறிந்து தீர்க்கும் வரை பழைய bot-ஐத் தொடங்க வேண்டாம். சேமித்த recovery வரியையும் சரிபார்த்த பிறகு மட்டுமே `SINGLE POLLER` உறுதியையும் பயன்படுத்தவும். |
| `exit_code=137` | `oom_killed=true` இருந்தால்தான் Docker OOM என்று உறுதிப்படுத்துகிறது. Python exception இல்லாமல் செயல்முறை நிற்கலாம். |

`TSU restored` மீட்பு நிலையை மட்டுமே காட்டுகிறது. `TSU evidence`-இல் உள்ள வடிகட்டப்பட்ட விவரங்கள் போதும். Docker inspect வெளியீடு, raw logs, database, .env, challenge அல்லது தனிப்பட்ட செய்திகளைப் பகிர வேண்டாம். Journal மீதமிருந்தால் முதலில் offline recovery நடைமுறையைப் பின்பற்றவும்.

## மொபைல் சோதனை

- Owner தனிப்பட்ட Telegram chat-இல் திரையில் வரும் `/start tsu_…` குறியீட்டை 3 நிமிடங்களுக்குள் அனுப்பவும். Owner menu மற்றும் OWNER CONTROL CENTRE இரண்டும் வர வேண்டும்.
- பின்வரும் ஐந்து கட்டளைகளையும் **தனித்தனியாக** அனுப்பவும். ஒவ்வொரு முறையும் பதில் வரும்வரை காத்திருக்கவும்.
  - `/integrations` → Integration Centre
  - `/dealers` → Dealer centre
  - `/myplan` → My Plan
  - `/my_library` → My Library
  - `/stories` அல்லது keyboard-இல் 📚 Stories → தமிழ் Story Universe. Android-இல் keyboard மறைந்து மீண்டும் திறக்கிறதா பார்க்கவும். iOS, Desktop தனியாகச் சரிபார்க்கவும். சின்னத்தின் வடிவம் Telegram தீர்மானிக்கும்.
- ஏற்கெனவே அனுமதி பெற்ற கதை அல்லது வெளியிடப்பட்ட இலவச preview இருந்தால் catalogue-இல் தேர்ந்தெடுக்கவும். Audio / Video → Ep button அழுத்தவும். Telegram-இல் இயக்கிப் பார்க்கவும். உண்மையான API பதிலில் பாதுகாப்பு உறுதியானால் மட்டுமே `protected-media` நிகழ்வு பதிவாகும். அந்த நிகழ்வு இல்லாதபோது கோப்புச் சோதனையை வெற்றி எனக் கருத வேண்டாம். சோதனை தானாக grant அல்லது கோப்பை உருவாக்காது.
- கடைசியாக `/finish` அனுப்பவும். இந்தப் பயிற்சியில் மற்ற நிர்வாக buttons, புதிய uploads, பணம், வாடிக்கையாளர் செயல்கள் அல்லது எழுத்து மாற்றங்களைப் பயன்படுத்த வேண்டாம். தொடர்பில்லாத update வந்தால் அதற்கு offset நகர்த்தாமல் பழைய poller-க்குத் திரும்பும். 409 வந்தால் போட்டி poller விசாரணை தேவை.
- அசல் catalogue → worker → bot தொடங்கி இரண்டு தனித்தனி polling heartbeats மற்றும் DB health சரியாக வேண்டும். அதன்பின் மட்டும் `observed.json` சேமிக்கப்படும். `/start` மீண்டும் அனுப்பி பழைய bot ஆரோக்கியமாக இயங்குவதைக் காணவும். இந்தப் பயிற்சி production வெளியீட்டைச் செய்யாது.
- உண்மையான சாதாரண வாடிக்கையாளருக்கான அணுகல், ஏற்கெனவே வழங்கப்பட்ட மற்றும் காலாவதியான அனுமதி, தடை, protected media, dealer expiry மற்றும் உண்மையான intake ஆகியவை சட்டப்பூர்வமான தனி சோதனைத் தரவுடன் நேரடியாக உறுதி செய்யப்பட வேண்டும். நேரடிச் சான்றுகள், UTC நேரம் மற்றும் முடிவுகளைப் பாதுகாப்பாகப் பதிவு செய்யவும். Token / raw updates / customer files எதையும் PR-இல் இட வேண்டாம்.

## மீட்பும் தானியக்கமும்

- கருவியின் கடைசி இரண்டு arguments எப்போதும் செயல் மற்றும் profile ஆகும். `prepare bot-only` image தயாரிப்பை மட்டும் செய்கிறது. `check bot-only` ஏற்கெனவே உள்ள candidate-ஐச் சரிபார்க்கும். `status bot-only` இயங்கும் சேவைகளைப் பார்க்கும். `recover bot-only` இடைநிறுத்தப்பட்ட transition-க்கு மட்டும். SSH துண்டிக்கப்பட்டால் சேமித்த offline recovery வரியைப் பயன்படுத்தவும்.
- சோதனை தோல்வி அல்லது production எழுதுவதற்கு முந்தைய தோல்வியில் பழைய image IDs கொண்ட அசல் services மீட்கப்படும். மற்றொரு poller அல்லது 409 இருந்தால் முதலில் காரணத்தைக் கண்டறியவும். புதிய production service ஏற்கெனவே எழுதக்கூடிய நிலையில் இருந்தால் மாற்றங்களை நிறுத்தி இன்னொரு snapshot எடுக்கும். `rollback bot-only` இதே பாதுகாப்புடன் செயலை நிறுத்தும். புதிய பதிவுகளை மீட்டாய்வு செய்து தற்போதைய DB நகலில் பழைய image பொருந்துவதை உறுதி செய்த பிறகு மட்டும் `recover` செய்யவும். பழைய backup தானாக live database மேல் எழுதப்படாது. Docker prune, volume deletion மற்றும் பழைய startup scripts பயன்படுத்த வேண்டாம்.
- உண்மையான owner பதில்கள், சரியான mode, application SHA, controller, config, image மற்றும் container IDs ஒன்றாக இணைக்கப்பட்டிருக்கும். Web சோதனைச் சான்று Bot-only வெளியீட்டுக்குச் செல்லாது. Staging மற்றும் production markers தாமாக உருவாக்கப்படாது.
- எதிர்காலத்தில் தனி அனுமதி கிடைத்த பிறகே [பாதுகாக்கப்பட்ட GitHub சூழல் மற்றும் tag நடைமுறை](SAME_BOT_TA.md#github--oracle-தானியக்கம்) பொருந்தும். `approve bot-only` 24 மணி நேரத்திற்குள் நடந்த நேரடிச் சோதனையையும் ஒரு மணி நேரத்திற்கான ஒருமுறை அனுமதியையும் தேவைப்படுத்தும். Main-இல் அதே SHA, வெற்றிகரமான push CI, Docker smoke, பழைய deploy skipped, exact staged/approved SHA, protected tag மற்றும் environment reviewer ஆகியவை அவசியம். இப்போது இந்த gates அனைத்தையும் முடக்கியே வைக்கவும். புதிய deploy job bot-only profile-ஐ வெளிப்படையாகத் தேர்வு செய்கிறது. Application அல்லது controller branch-ஐத் தானாக merge செய்யாது.


## வெளியீட்டு அனுமதி பெற்ற பின் மட்டும்

GitHub-ல் `main`, `ops/same-bot-release`, `tsu-promote-*` tag பாதுகாப்பு வேண்டும். `approved-production` environment-இல் வேறு reviewer, self-review தடை, `tsu-promote-*` tag மட்டும் custom deployment policy-ஆக அமைக்க வேண்டும். Runner-க்கு அந்த metadata-ஐப் படிக்க அனுமதி தேவை. `TSU_LEGACY_DEPLOY_ENABLED` எப்போதும் OFF. GitHub 403, காலாவதி, சான்று mismatch, source மற்றும் vault ஒன்றாக இருப்பது, அனுமதி இல்லாத channel, pending update ஆகியவை வந்தால் நிறுத்த வேண்டும்.

தனி அனுமதி பெற்ற promotion-இல் பழைய poller நின்ற பிறகு queue மீண்டும் சரிபார்க்கப்படும். புதிய poller-ன் இரண்டு heartbeat-களுக்குப் பின் அதே container-ஐ நிறுத்தி 30 வினாடி காத்திருந்து மீண்டும் தொடங்கும். அதன் பிறகு health, புதிய heartbeat, identity மற்றும் OOM நிலை சரியாக இருந்தால் மட்டுமே active பதிவு எழுதப்படும். Deployment அனுமதியில்லாத `next` வழி இதை இயக்காது. வாடிக்கையாளர் அணுகல், உண்மையான கோப்புகள், சேவை தொடர்ச்சி மற்றும் பணச் சோதனை தனித்தனியாக நிரூபிக்கப்பட வேண்டும்.
