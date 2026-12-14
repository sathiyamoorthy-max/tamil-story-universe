# ஏற்கெனவே Docker Compose மூலம் இயங்கும் a524946 பதிப்பில் History Reader

[PR #2](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2) தொடக்கத்தில் உள்ள **compose-history** கட்டளை மட்டும் பயன்படுத்தவும். இது சேவையை வெளியிடும் கட்டளை அல்ல. பழைய release சோதனையை இயக்கவோ அங்கீகாரப் பதிவு உருவாக்கவோ தேவையில்லை. Setup-க்கு production Docker பயனரின் தனிப்பட்ட SSH terminal, GitHub read access, ARM64 Ubuntu மற்றும் user systemd தேவை.

1. ஏற்கெனவே bot, worker, catalogue மூன்றும் ஒரே Compose project-இல் ஆரோக்கியமாக இயங்க வேண்டும். கருவி project அடைவு, service பெயர்கள், container மற்றும் image ID, CPU architecture, கட்டளை, செயலிக் கோப்புகளின் Git hashes, ஒரே database volume, bot-only அமைப்பு, தனிப்பட்ட .env, owner, payments OFF, Telegram bot அடையாளம், source rights மற்றும் vault அணுகலைச் சரிபார்க்கும். Git branch பெயரையோ ஒரு Docker tag-ஐயோ மட்டும் நம்பாது. Release நடந்து கொண்டிருந்தாலோ சரிபார்ப்பு தோல்வியடைந்தாலோ நிற்கும். எந்தத் தவறையும் சரிசெய்ய போலி active.json அல்லது TSU_TESTED_SHA சேர்க்க வேண்டாம்.
2. Source ID-ஐ SSH-இல் உள்ளிடவும். தனிப்பட்ட கட்டளையில் ஏற்கெனவே இருந்தால் மீண்டும் கேட்காது. LINGER கேட்டால் இந்த Linux பயனரின் systemd user services SSH துண்டித்த பின்னரும் தொடர நிர்வாக அனுமதி இருந்தால் மட்டும் உறுதி செய்யவும். புதிய system packages நிறுவப்படாது. Telethon தனி venv-இல் பதிப்பு மற்றும் SHA-256 சரிபார்த்து நிறுவப்படும்.
3. [my.telegram.org](https://my.telegram.org) மூலம் சொந்த API ID, API hash பெறவும். உள்ளீடு மறைக்கப்பட்ட SSH கேள்விகளில் மட்டும் API ID, API hash, owner phone, Telegram login code, தேவைப்பட்டால் 2FA password கொடுக்கவும். Bot token கேட்கப்படாது. முழுக் கணக்கு அணுகலுக்குரிய session-ஐ bot, Git, logs, backups, screenshots அல்லது chat-இல் பகிர வேண்டாம். தனிப்பட்ட ~/.local/state/tsu-history அடைவில் session மற்றும் reader-க்கான compose-reader.json இருக்கும். இது release approval ஆகப் பயன்படுத்தப்படாது.
4. tsu-history.service தொடங்கியதும் உரிமை பெற்ற ready சேனல்கள் தங்களது சேமித்த checkpoint-இலிருந்து தொடரும். Pause, authorization, rate limits மற்றும் protected content விதிகள் தொடரும். பழைய media பதிவிறக்கப்படாது. Source பதிவுகளும் vault-உம் மாறாது. முதல் ஐந்து நிமிடங்கள் வரை SSH முன்னேற்றம் தெரியும். Reader தொடங்கிவிட்ட பிறகு Ctrl+C மூலம் முன்னேற்றக் காட்சியை மட்டும் நிறுத்தலாம். அதே setup கட்டளையை மீண்டும் இயக்கினால் இயங்கும் reader இரண்டாவது முறையாகத் தொடங்காது.
5. Telegram → /channels → Connected Channels → கதை → புதுப்பி. பார்த்த செய்திகள், செய்தி ID, தனி episode எண்கள், கடைசி எண், இடைவெளிகள், நகல்கள், ஆய்வு தேவை, சேமித்தவை, இயக்கத் தகுதி ஆகியவை வெவ்வேறு கணக்குகள். பட்டியல் முடியும் வரை எண்ணிக்கை தற்காலிகமானது. பட்டியல் முடிந்த பிறகும் import செய்யாத பகுதிகள் இயக்கத் தயாராக இருக்காது. புதிய release அனுமதி அல்லது விற்பனை இதனால் இயக்கப்படாது.
6. நிறுத்த வேண்டியபோது systemctl --user disable --now tsu-history.service மூலம் reader சேவையை மட்டும் நிறுத்தலாம். முழு session அணுகலை ரத்து செய்ய Telegram Settings → Devices-இல் உரிய session மட்டும் முடிக்கவும்.

---

கீழே உள்ளது தனி release controller மூலம் செய்யப்படும் வெளியீட்டுக்கான ஆவணம். மேலுள்ள Compose reader அமைப்புக்கு இந்தப் படிகள் தேவையில்லை.

# Oracle · அதே Telegram bot-இல் நேரடிச் சோதனை

[பயன்பாட்டு வழிகாட்டி](https://github.com/sathiyamoorthy-max/tamil-story-universe/blob/a524946ad2b55a680a96bb6d2abeba2cabfef8a7/CHANNELS_TA.md) · [PR #2 SSH கட்டளை](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2)

| பகுதி | சரிபார்க்கப்படும் பதிப்பு |
|---|---|
| தற்போதைய production | `357db3b2550a9834987d034855a5f6c84e690359` |
| புதிய செயலி | `a524946ad2b55a680a96bb6d2abeba2cabfef8a7` |
| ஏற்கெனவே உள்ள ARM64 image | `tsu-candidate:357db3b` |
| முறை | `bot-only` |
| கணக்கு | @TamilStoryUniversebot |
| உள்ளூர் health | `127.0.0.1:8091/health` |

ஒரே bot, அதே .env, owner ID, database, Docker volumes தொடரும். இணைய domain, Mini App, webhook, புதிய NGINX configuration அல்லது இரண்டாவது bot தேவையில்லை. Telegram Cloud API-யிலிருந்து புதிய பெரிய கோப்புகளைப் பதிவிறக்குவதற்கான வரம்பு மாறாது.

## SSH நடைமுறை

1. Oracle-இல் தற்போதைய TSU-ஐ இயக்கும் Docker user-ஆக Bash-இல் [PR #2](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2) மேல் உள்ள ஒரே கட்டளையை இயக்கவும். இயல்பான அடைவு `$HOME/tamil-story-universe`. வேறு அடைவாக இருந்தால் `TSU_DEPLOY_ROOT` தற்போதைய Compose project-ஐக் குறிக்க வேண்டும். கருவி private GitHub read access மற்றும் locally trusted SSH host key-ஐப் பயன்படுத்தும். தற்போதைய branch, .env மற்றும் இயங்கும் containers-ஐ installer மாற்றாது.
2. `next bot-only` தற்போதைய `tsu-candidate:357db3b` image-ஐ சரிபார்த்து அதில் மாற்றப்பட்ட Python கோப்புகளை மட்டும் Git object-களிலிருந்து சேர்க்கும். `tsu-candidate:a524946` ஏற்கெனவே இருந்தால் அதைச் சரிபார்த்து பயன்படுத்தும். Docker build context-இல் .env இல்லை. Network download, package installation, compiler, புதிய base image எதுவும் இல்லை.
   - ஏற்கெனவே private vault இருந்தால் அதைப் பயன்படுத்தும். இல்லாவிட்டால் உங்களுக்குச் சொந்தமான private channel-இல் தற்போதைய bot-ஐ post அனுமதியுடன் admin ஆக்கி அதன் `-100…` ID மட்டும் கொடுக்கவும். Public username அல்லது discussion link கூடாது. Bot-ன் `getChat` மற்றும் `getChatMember` தகவல் மட்டும் சரிபார்க்கப்படும். புதிய ID அதே Docker user-ன் தனிப்பட்ட `vault.json` கோப்பில் மட்டும் சேமிக்கப்படும். Enter அழுத்தினால் vault இல்லாத menu trial மட்டும். Vault இல்லாமல் வெளியீட்டு ஒப்புதல் கிடையாது.
   - உண்மையான `.env` மாறாது. Candidate-இல் Telegram முதன்மைச் சேமிப்பாக இருக்கும். Playback cache அதிகபட்சம் 256 MiB, 16 கோப்புகள், 30 நிமிடங்கள். ஏற்கெனவே குறைவாக இருந்தால் அதுவே தொடரும். குறைந்தது 2 GiB disk reserve. Studio, local imports மற்றும் bridge முடக்கப்படும். Production-க்கு அனுமதி கிடைத்தால் மட்டும் bot 768 MiB, worker 1280 MiB, catalogue 1024 MiB வரம்புகள் அமலும். இதே ID மற்றும் policy புதிய சான்றுடன் இணைக்கப்படும். முந்தைய உள்ளூர் media அழிக்கப்படாது.
3. அசல் 3 services மட்டும் அதே volume-ஐப் பயன்படுத்துவதை உறுதி செய்யவும். குறைந்தது 2 GiB கிடைக்கும் RAM, /data-இல் 8 GiB காலியிடம், private backup-க்கு 2 GiB மற்றும் database + WAL 320 MiB-க்குள் தேவை. அசல் bot identity, webhook இல்லாமை, payment switches, owner, Git மற்றும் பழைய / புதிய image உள்ளடக்கம் சரிபார்க்கப்படும். மற்ற host-இல் இதே token-க்கு poller, cron அல்லது updater இல்லை என்பதைப் பொறுப்பாளர் உறுதிப்படுத்த வேண்டும். `tamil-story-update.timer` செயல்பட்டால் HOLD.
4. இந்த நேரத்தில் சேவை இன்னும் இயங்கும். Offline recovery வரியைச் சேமிக்கவும். சமீபத்திய encrypted off-host backup-இல் database, .env மற்றும் தனிப்பட்ட உள்ளூர் கோப்புகளைச் சரிபார்த்து தனி இடத்தில் மீட்டிருக்க வேண்டும். நிலுவையிலுள்ள imports, grants, deliveries மற்றும் payment updates முடிந்திருக்க வேண்டும். அறிவித்த maintenance நேரத்தில் மட்டும் திரையில் கேட்கப்படும் `WINDOW` மற்றும் முழு SHA-ஐ உறுதிப்படுத்தவும். மற்ற நேரத்தில் Enter அழுத்தினால் downtime தொடங்காது.
5. பழைய bot → worker → catalogue நிறுத்தப்படும். WAL உட்பட சரிபார்க்கப்பட்ட காப்புநகல் `~/.local/state/tsu-same-bot` அடைவில் பயனருக்கு மட்டும் படிக்கக்கூடிய கோப்பாக இருக்கும். இது local plaintext நகல். நீண்டகால பாதுகாப்புக்கு encrypted backup வைத்திருக்க வேண்டும். அசல் volume read-only. சோதனை நகல் மட்டும் RAM-இல் எழுதப்படும். தற்காலிக வரம்பு 0.75 CPU, 1 GiB RAM, 640 MiB tmpfs. சோதனை 8 நிமிடங்களுக்குள் முடியும். Backup, நிறுத்தம் மற்றும் மீட்புக்கு கூடுதல் நேரம் ஒதுக்கவும்.

## சேவையை நிறுத்துவதற்கு முன்

- `next` இரண்டு polling heartbeat-கள், worker heartbeat, முந்தைய version-ன் முழு manifest மற்றும் தற்போதைய சேவைகளைச் சரிபார்க்கும். முன்பு controller வழியாக வெளியிட்டிருந்தால் பழைய active session, journal, image IDs, poller script, service labels, vault, configuration ஒத்திருக்க வேண்டும். Compose என்றால் அதற்குரிய project, command, network, volume மற்றும் மூன்று செயலிகளின் மூலக் கோப்புகளும் சரிபார்க்கப்படும். முந்தைய SHA-க்கான சான்று பயன்படுத்தப்படாது.
- இயங்கும் SQLite தரவுத்தளத்தில் WAL உட்பட புதிய நகலை SQLite backup API மூலம் உருவாக்கும். கடைசி இணைப்பு மூடப்பட்ட WAL தரவுத்தளத்தில் துணைக் கோப்புகள் இல்லாவிட்டால், கோப்பு அடையாளம், நேரம், journal நிலை மற்றும் இரண்டு வாசிப்புகளின் SHA-256 மதிப்பு மாறவில்லை என உறுதிப்படுத்திய தனி tmpfs நகலை மட்டும் திறக்கும். மாற்றம் தெரிந்தால் நிறுத்தப்படும். அசல் volume படிக்க மட்டும். தற்காலிக நகலுக்கு 384 MiB tmpfs, தனி helper-க்கு 640 MiB RAM, 0.5 CPU, network இல்லை. நகலின் integrity, foreign keys, தேவையான tables மற்றும் முடிவுறாத Telegram அனுப்புதல்கள் சரிபார்க்கப்படும். இந்த நகல் முன்சோதனை முடிந்ததும் நீக்கப்படும். WAL படிக்க இயலாவிட்டால் சோதனை நிற்கும். WAL அல்லது SHM கோப்புகளை கைமுறையாக நீக்கக் கூடாது. பராமரிப்பில் சேவைகளை நிறுத்தியபின் தனியான நிரந்தர cold backup எடுக்கப்படும்.
- அதே SHA மற்றும் அமைப்புக்கான முழுமையான புதிய trial சான்று இருந்தால் 24 மணி நேரத்திற்குள் மீண்டும் downtime கோரப்படாது. மீண்டும் இதே கட்டளையைப் பயன்படுத்தி Enter அழுத்தினால் முடியும். எழுத்துப்பூர்வமான தனி அனுமதிக்குப் பிறகு மட்டும் APPROVE தேர்வு செய்யவும். அது நிரந்தர வெளியீட்டுக்கான GitHub நிபந்தனைகளை மாற்றாது.
- சோதனை container-க்கு production volume தொடர்போ வெளியே திறந்த port-ஓ கிடையாது. நகல் stdin வழியாக tmpfs-க்கு வரும். உள்ளேயும் SHA-256 சரிபார்க்கப்படும். அதே image ID, user 10001, read-only root, network, CPU, RAM, tmpfs, கட்டுப்படுத்தப்பட்ட configuration பயன்படுத்தப்படும். database தொடக்கம், imports, owner, Bot-only, HTTP listener, உள்ளூர் `/health`, SQLite வாசிப்பு, மாதிரி polling மற்றும் owner menu சரிபார்க்கப்படும்.
- வெளியே Telegram-க்கு `getMe` மற்றும் `getWebhookInfo` மட்டும் அனுமதி. மாதிரி menu பதில்கள் உள்ளூரிலேயே முடியும். உண்மையான `getUpdates`, offset மாற்றம், Telegram அனுப்புதல், webhook மாற்றம் அல்லது live receipt உருவாக்கம் கிடையாது. ஏற்கெனவே இயங்கும் அசல் poller தொடர்ந்து செயல்படும்.
- `Diagnostic passed` பிறகே `WINDOW` அனுமதி கேட்கப்படும். முன்சோதனை மட்டும் வேண்டுமானால் Enter அழுத்தவும். `Cancelled before downtime` எதிர்பார்க்கப்படும். பராமரிப்பு நேரத்தில் அனுமதித்த பிறகு நிறுத்தத்திற்கு முன்பும், புதிய cold snapshot எடுத்துப் பழைய poller நின்ற பிறகு trial-இலும் webhook மற்றும் pending updates மீண்டும் சரிபார்க்கப்படும். நேரடிச் சோதனைக்கு முந்தைய பழைய நகல் பயன்படுத்தப்படாது.

## HOLD வந்தால்

`TSU evidence` வரியையும் `~/.local/state/tsu-same-bot/*-diagnostic-evidence.json` அல்லது `*-window-evidence.json` கோப்பையும் பார்க்கவும். நேரம் Unix seconds. `controller` என்பது இயங்கிய இரண்டு Python கோப்புகளின் SHA-256. `source` மற்றும் `line` அந்த controller அல்லது application பதிப்பின் கோப்பைக் குறிக்கும். Docker-இல் `python -c` மூலம் இயக்கப்படும் நிரலுக்கு `window.py` என்று காட்டப்படும். `controller_error` வெளிப்புற நிரலின் பிழை. `null` என்பது விவரம் கிடைக்கவில்லை. அடையாளம் தெரியாத exception வகை `OtherError` ஆகும். கோப்பின் அனுமதி `0600`. தகவலைச் சேமிக்க முடியாவிட்டால் trial container நீக்கப்படாது.

| நிலை | செய்ய வேண்டியது |
|---|---|
| `host-snapshot`, `snapshot-digest`, `sqlite-check` | அசல் பயனர், SQLite மற்றும் WAL வாசிப்பு, digest மற்றும் நகலின் நிலையை உள்ளூரில் சரிபார்க்கவும். Live DB மேல் நகலை எழுத வேண்டாம். |
| `imports`, `owner-config`, `app-start`, `bind`, `health` | பதிவான source line, image மற்றும் runtime அமைப்பைப் பார்க்கவும். NGINX மாற்றம் தேவையில்லை. |
| `get-me`, `account`, `webhook` | Telegram இணைப்பு, அடையாளம் மற்றும் webhook நிலையைச் சரிபார்க்கவும். தானாக webhook நீக்கப்படாது. |
| `pending-updates`, `validate-owner`, `native-step` | சோதனை ஏற்காத update-ஐ அசல் poller கையாள விடவும். Queue-ஐக் காலி செய்யும் அழைப்புகள், கைமுறை `getUpdates` அல்லது offset மாற்றம் வேண்டாம். |
| `http=409` அல்லது `conflict` | போட்டி poller-ஐக் கண்டறிந்து தீர்க்கும் வரை பழைய bot-ஐத் தொடங்க வேண்டாம். சேமித்த recovery வரியையும் சரிபார்த்த பிறகு மட்டுமே `SINGLE POLLER` உறுதியையும் பயன்படுத்தவும். |
| `exit_code=137` | `oom_killed=true` இருந்தால்தான் Docker OOM என்று உறுதிப்படுத்துகிறது. Python exception இல்லாமல் செயல்முறை நிற்கலாம். |

`TSU restored` மீட்பு நிலையை மட்டுமே காட்டுகிறது. `TSU evidence`-இல் உள்ள வடிகட்டப்பட்ட விவரங்கள் போதும். Docker inspect வெளியீடு, raw logs, database, .env, challenge அல்லது தனிப்பட்ட செய்திகளைப் பகிர வேண்டாம். Journal மீதமிருந்தால் முதலில் offline recovery நடைமுறையைப் பின்பற்றவும்.

## மொபைல் சோதனை

- Owner தனிப்பட்ட Telegram chat-இல் திரையில் வரும் `/start tsu_…` குறியீட்டை 3 நிமிடங்களுக்குள் அனுப்பவும். Owner menu மற்றும் OWNER CONTROL CENTRE இரண்டும் வர வேண்டும்.
- பின்வரும் ஆறு கட்டளைகளையும் **தனித்தனியாக** அனுப்பவும். ஒவ்வொரு முறையும் பதில் வரும்வரை காத்திருக்கவும்.
  - `/channels` → 📡 சேனல்கள்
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


## புதிய பதிப்பு active ஆன பிறகு அதே SSH கட்டளையில் கிடைக்கும் தேர்வுகள்

1. **HISTORY** ஒருமுறை மட்டும். `python3-venv`, Docker அனுமதி, user systemd மற்றும் நிர்வாகி அனுமதித்த linger தேவை. உரிமையாளர் SSH அமர்வில் மட்டுமே சொந்த [Telegram API](https://my.telegram.org) ID, hash, தொலைபேசி எண், login code, தேவையானால் 2FA அளிக்கவும். இவற்றை bot, GitHub, screenshot அல்லது .env-ல் பகிர வேண்டாம். அதே Telegram owner-க்கு மட்டும் அனுமதி. Telegram session முழுக் கணக்கு அணுகலுக்குச் சமம். Reader-ல் metadata வாசிப்பு மட்டும் நடைபெறும். தனிப்பட்ட `~/.local/state/tsu-history` அடைவை வேறு பயனர்கள், Git, bot container மற்றும் backups-லிருந்து விலக்கவும். பதிப்பு மற்றும் SHA-256 நிர்ணயித்த Python packages தனி சூழலில் நிறுவப்படும். Reader user service 256 MiB RAM மற்றும் 20% CPU வரம்புடன் இயங்கும். நிறுத்த systemd user service `tsu-history.service`-ஐ disable செய்து நிறுத்தவும். அணுகலை ரத்து செய்ய Telegram Settings → Devices-இல் அதற்குரிய session-ஐ மட்டும் நிறுத்தவும்.
2. **Telegram** → /channels → Connect Channel → சேமித்த மூலத்தைத் தேர்வு செய்யவும் அல்லது ID அனுப்பவும். அனுமதியும் ஒரே கதை mapping-உம் ஏற்கெனவே சரியாக இருந்தால் அதையே பயன்படுத்தும். உரிமம் காலாவதியானால் மீளாய்வு தேவை. சேமிப்பிடத்தை மீண்டும் அமைக்க வேண்டாம். Connected Channels-இல் முழுப் பட்டியல் முடியும் வரை காத்திருக்கவும். பிறகு படிப்படியாக சிறிய அனுமதிக்கப்பட்ட audio/video மட்டும் சோதிக்கவும்.
3. **VERIFY** → source ID. Read-only தரவுத்தள அறிக்கை மட்டும். கடைசியாகச் சரிபார்த்த நேரம் UTC, முடிந்த நேரம், வாசித்த செய்திகள், கண்ட ஊடகங்கள், தனி எண்கள், இடைவெளி, நகல், ஆய்வுக்குரியவை, சேமித்தவை, இயக்கத் தகுதி, File Copy/SavePro வெற்றிகரமான origin பதிவுகள் மற்றும் 48 மணி நேரத்தில் owner தவிர மற்றவர்களுக்கு அனுப்பிய எண்ணிக்கை கிடைக்கும். முழுமையற்ற scan, தெளிவில்லாத அனுப்புதல் தனியாக நிறுத்தப்படும். `imported` ஒரே கதையில் பொருந்திய எண்கள். வெவ்வேறு மூலங்களுக்கு அவற்றைக் கூட்டக் கூடாது. `playable` உள்ளூர் நிபந்தனைகளை மட்டுமே குறிக்கும். உண்மையான playback-ஐ வாடிக்கையாளர் கணக்கில்தான் நிரூபிக்க முடியும்.
4. **RECOUNT** → source ID → RECOUNT. சேனலில் புதிய பதிவுகள் வராத நேரத்தில் முழு scan முடிந்த பின் பயன்படுத்தவும். அதே owner session இருமுறை பயன்படுத்தப்படாமல் history reader சேவை மட்டும் தற்காலிகமாக நிறுத்தப்படும். அசல் bot தொடரும். Telegram மூலம் தனியாகக் கிடைக்கும் செய்திகள் புதியதிலிருந்து பழையதாக metadata மட்டும் படிக்கப்படும். செய்தி ID, வகை, எண், தெளிவின்மை மற்றும் அளவின் வரிசைப்படுத்தப்பட்ட SHA-256 மதிப்பு உள்ளூர் பதிவுடன் பொருந்த வேண்டும். ஒரே parser இரு முறையிலும் பயன்படும். முடிவு கிடைத்தாலும் சில caption-களையும் முரண்பட்ட எண்களையும் நேரில் ஒப்பிடவும். மறைக்கப்பட்ட வரலாற்றுக்கோ வேறு account-க்கோ இது ஆதாரம் கிடையாது. Source மாறினால் தனிப்பட்ட சேனலில் Sync Now மூலம் மறுபடியும் பட்டியலிடவும். சோதனை முடிவிலும் சாதாரண பிழையிலும் reader மீண்டும் தொடங்கும். SSH அல்லது host தடைபட்டால் சேவை நிலையைச் சரிபார்க்கவும்.
5. File Copy → தேர்வு · Audio, SavePro → தேர்வு · Video வழியாக ஒவ்வொன்றிலும் ஒரு சிறிய கோப்பின் எண்ணை அனுப்பிச் சோதிக்கவும். அடுத்த 10 தகுதியுள்ள பகுதிகள் வரை ஒரு batch. Task History-இல் stored மற்றும் vault origin பதிவுகளைப் பார்க்கவும். uncertain வந்தால் கைமுறைச் சரிபார்ப்புக்கு முன் மீண்டும் அனுப்ப வேண்டாம். புதிய அனுமதிக்கப்பட்ட பதிவைச் சேர்த்து ஒற்றை import மட்டும் ஆனதா சரிபார்க்கவும். Bulk Connect-இல் உண்மையான அனுமதி உள்ள சேனல்களை மட்டும் பயன்படுத்தவும். சோதனைக்கு கற்பனை எண்ணிக்கைகள் வேண்டாம்.
6. சாதாரண பயனருக்கு விற்பனை இல்லாத காலவரையறைச் சலுகை அளித்து Audio / Video, 1-10 → அடுத்த 10 → 11-20, குறிப்பிட்ட எண், தொடர, காலாவதி, தடை ஆகியவற்றைச் சரிபார்க்கவும். ஏற்கெனவே அனுப்பியதைத் திரும்பப்பெறும் உத்தரவாதம் இல்லை. இந்தச் சோதனை விற்பனைக்கான அனுமதி வழங்காது. Cloud Bot API வழியாகப் புதிதாகச் சரிபார்க்கும் பதிவிறக்கம் 20 MiB வரை. தனி Local Bot API சோதனை இல்லாமல் பெரிய அளவுக்கு மாற வேண்டாம்.
