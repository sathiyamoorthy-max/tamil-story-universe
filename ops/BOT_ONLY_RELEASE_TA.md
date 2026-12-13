# Oracle · அதே Telegram bot-இல் நேரடிச் சோதனை

[பயன்பாட்டு வழிகாட்டி](../BOT_ONLY_TA.md) · [PR #2 SSH கட்டளை](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2)

| பகுதி | சரிபார்க்கப்படும் பதிப்பு |
|---|---|
| தற்போதைய production | `8a911a6e92a001fa4c38d9ded32b5727a5685b61` |
| ஏற்கெனவே உள்ள ARM64 base image | `tsu-candidate:1e8a08b` |
| புதிய செயலி | `c7dff708f3ffa7df96d39965fe08d1bb6ea49f77` |
| புதிய local image | `tsu-candidate:c7dff70` |
| முறை | `bot-only` |
| கணக்கு | @TamilStoryUniversebot |
| உள்ளூர் health | `127.0.0.1:8091/health` |

ஒரே bot, அதே .env, owner ID, database, Docker volumes தொடரும். இணைய domain, Mini App, webhook, புதிய NGINX configuration அல்லது இரண்டாவது bot தேவையில்லை. Telegram Cloud API-யிலிருந்து புதிய பெரிய கோப்புகளைப் பதிவிறக்குவதற்கான வரம்பு மாறாது.

## SSH நடைமுறை

1. Oracle-இல் தற்போதைய TSU-ஐ இயக்கும் Docker user-ஆக Bash-இல் [PR #2](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2) மேல் உள்ள ஒரே கட்டளையை இயக்கவும். இயல்பான அடைவு `$HOME/tamil-story-universe`. வேறு அடைவாக இருந்தால் `TSU_DEPLOY_ROOT` தற்போதைய Compose project-ஐக் குறிக்க வேண்டும். கருவி private GitHub read access மற்றும் locally trusted SSH host key-ஐப் பயன்படுத்தும். தற்போதைய branch, .env மற்றும் இயங்கும் containers-ஐ installer மாற்றாது.
2. `window bot-only` தேர்வில் முதலில் முன்சோதனையும் image தயாரிப்பும் நடக்கும். Git-இலுள்ள Python கோப்புகளை மட்டும் 1e8a08b image-இல் சேர்த்து ஒரு layer உருவாக்கும். ஏற்கெனவே புதிய image இருந்தால் சரிபார்த்து மீண்டும் பயன்படுத்தும். முழு catalogue, Git metadata, .env, secrets ஆகியவை Docker build context-இல் சேராது. புதிய packages அல்லது compiler தேவையில்லை. Ubuntu 24.04, ARM64, Docker BuildKit, Compose v2 மற்றும் Python 3.12 தேவை.
3. அசல் 3 services மட்டும் அதே volume-ஐப் பயன்படுத்துவதை உறுதி செய்யவும். குறைந்தது 2 GiB கிடைக்கும் RAM, /data-இல் 8 GiB காலியிடம், private backup-க்கு 2 GiB மற்றும் database + WAL 320 MiB-க்குள் தேவை. அசல் bot identity, webhook இல்லாமை, payment switches, owner, Git மற்றும் பழைய / புதிய image உள்ளடக்கம் சரிபார்க்கப்படும். மற்ற host-இல் இதே token-க்கு poller, cron அல்லது updater இல்லை என்பதைப் பொறுப்பாளர் உறுதிப்படுத்த வேண்டும். `tamil-story-update.timer` செயல்பட்டால் HOLD.
4. இந்த நேரத்தில் சேவை இன்னும் இயங்கும். Offline recovery வரியைச் சேமிக்கவும். சமீபத்திய encrypted off-host backup-இல் database, .env மற்றும் தனிப்பட்ட உள்ளூர் கோப்புகளைச் சரிபார்த்து தனி இடத்தில் மீட்டிருக்க வேண்டும். நிலுவையிலுள்ள imports, grants, deliveries மற்றும் payment updates முடிந்திருக்க வேண்டும். அறிவித்த maintenance நேரத்தில் மட்டும் திரையில் கேட்கப்படும் `WINDOW` மற்றும் முழு SHA-ஐ உறுதிப்படுத்தவும். மற்ற நேரத்தில் Enter அழுத்தினால் downtime தொடங்காது.
5. பழைய bot → worker → catalogue நிறுத்தப்படும். WAL உட்பட சரிபார்க்கப்பட்ட காப்புநகல் `~/.local/state/tsu-same-bot` அடைவில் பயனருக்கு மட்டும் படிக்கக்கூடிய கோப்பாக இருக்கும். இது local plaintext நகல். நீண்டகால பாதுகாப்புக்கு encrypted backup வைத்திருக்க வேண்டும். அசல் volume read-only. சோதனை நகல் மட்டும் RAM-இல் எழுதப்படும். தற்காலிக வரம்பு 0.75 CPU, 1 GiB RAM, 640 MiB tmpfs. சோதனை 8 நிமிடங்களுக்குள் முடியும். Backup, நிறுத்தம் மற்றும் மீட்புக்கு கூடுதல் நேரம் ஒதுக்கவும்.

## மொபைல் சோதனை

- Owner தனிப்பட்ட Telegram chat-இல் திரையில் வரும் `/start tsu_…` குறியீட்டை 3 நிமிடங்களுக்குள் அனுப்பவும். Owner menu மற்றும் OWNER CONTROL CENTRE இரண்டும் வர வேண்டும்.
- பின்வரும் நான்கு கட்டளைகளையும் **தனித்தனியாக** அனுப்பவும். ஒவ்வொரு முறையும் பதில் வரும்வரை காத்திருக்கவும்.
  - `/dealers` → Dealer centre
  - `/myplan` → My Plan
  - `/my_library` → My Library
  - `/stories` → தமிழ் Story Universe
- ஏற்கெனவே அனுமதி பெற்ற கதை அல்லது வெளியிடப்பட்ட இலவச preview இருந்தால் catalogue-இல் தேர்ந்தெடுக்கவும். Audio / Video → Ep button அழுத்தவும். Telegram-இல் இயக்கிப் பார்க்கவும். உண்மையான API பதிலில் பாதுகாப்பு உறுதியானால் மட்டுமே `protected-media` நிகழ்வு பதிவாகும். அந்த நிகழ்வு இல்லாதபோது கோப்புச் சோதனையை வெற்றி எனக் கருத வேண்டாம். சோதனை தானாக grant அல்லது கோப்பை உருவாக்காது.
- கடைசியாக `/finish` அனுப்பவும். இந்தப் பயிற்சியில் மற்ற நிர்வாக buttons, புதிய uploads, பணம், வாடிக்கையாளர் செயல்கள் அல்லது எழுத்து மாற்றங்களைப் பயன்படுத்த வேண்டாம். தொடர்பில்லாத update வந்தால் அதற்கு offset நகர்த்தாமல் பழைய poller-க்குத் திரும்பும். 409 வந்தால் போட்டி poller விசாரணை தேவை.
- அசல் catalogue → worker → bot தொடங்கி இரண்டு தனித்தனி polling heartbeats மற்றும் DB health சரியாக வேண்டும். அதன்பின் மட்டும் `observed.json` சேமிக்கப்படும். `/start` மீண்டும் அனுப்பி பழைய bot ஆரோக்கியமாக இயங்குவதைக் காணவும். இந்தப் பயிற்சி production வெளியீட்டைச் செய்யாது.
- உண்மையான சாதாரண வாடிக்கையாளருக்கான அணுகல், ஏற்கெனவே வழங்கப்பட்ட மற்றும் காலாவதியான அனுமதி, தடை, protected media, dealer expiry மற்றும் உண்மையான intake ஆகியவை சட்டப்பூர்வமான தனி சோதனைத் தரவுடன் நேரடியாக உறுதி செய்யப்பட வேண்டும். நேரடிச் சான்றுகள், UTC நேரம் மற்றும் முடிவுகளைப் பாதுகாப்பாகப் பதிவு செய்யவும். Token / raw updates / customer files எதையும் PR-இல் இட வேண்டாம்.

## மீட்பும் தானியக்கமும்

- கருவியின் கடைசி இரண்டு arguments எப்போதும் செயல் மற்றும் profile ஆகும். `prepare bot-only` image தயாரிப்பை மட்டும் செய்கிறது. `check bot-only` ஏற்கெனவே உள்ள candidate-ஐச் சரிபார்க்கும். `status bot-only` இயங்கும் சேவைகளைப் பார்க்கும். `recover bot-only` இடைநிறுத்தப்பட்ட transition-க்கு மட்டும். SSH துண்டிக்கப்பட்டால் சேமித்த offline recovery வரியைப் பயன்படுத்தவும்.
- சோதனை தோல்வி அல்லது production எழுதுவதற்கு முந்தைய தோல்வியில் பழைய image IDs கொண்ட அசல் services மீட்கப்படும். மற்றொரு poller அல்லது 409 இருந்தால் முதலில் காரணத்தைக் கண்டறியவும். புதிய production service ஏற்கெனவே எழுதக்கூடிய நிலையில் இருந்தால் மாற்றங்களை நிறுத்தி இன்னொரு snapshot எடுக்கும். `rollback bot-only` இதே பாதுகாப்புடன் செயலை நிறுத்தும். புதிய பதிவுகளை மீட்டாய்வு செய்து தற்போதைய DB நகலில் பழைய image பொருந்துவதை உறுதி செய்த பிறகு மட்டும் `recover` செய்யவும். பழைய backup தானாக live database மேல் எழுதப்படாது. Docker prune, volume deletion மற்றும் பழைய startup scripts பயன்படுத்த வேண்டாம்.
- உண்மையான owner பதில்கள், சரியான mode, application SHA, controller, config, image மற்றும் container IDs ஒன்றாக இணைக்கப்பட்டிருக்கும். Web சோதனைச் சான்று Bot-only வெளியீட்டுக்குச் செல்லாது. Staging மற்றும் production markers தாமாக உருவாக்கப்படாது.
- எதிர்காலத்தில் தனி அனுமதி கிடைத்த பிறகே [பாதுகாக்கப்பட்ட GitHub சூழல் மற்றும் tag நடைமுறை](SAME_BOT_TA.md#github--oracle-தானியக்கம்) பொருந்தும். `approve bot-only` 24 மணி நேரத்திற்குள் நடந்த நேரடிச் சோதனையையும் ஒரு மணி நேரத்திற்கான ஒருமுறை அனுமதியையும் தேவைப்படுத்தும். Main-இல் அதே SHA, வெற்றிகரமான push CI, Docker smoke, பழைய deploy skipped, exact staged/approved SHA, protected tag மற்றும் environment reviewer ஆகியவை அவசியம். இப்போது இந்த gates அனைத்தையும் முடக்கியே வைக்கவும். புதிய deploy job bot-only profile-ஐ வெளிப்படையாகத் தேர்வு செய்கிறது. Application அல்லது controller branch-ஐத் தானாக merge செய்யாது.
