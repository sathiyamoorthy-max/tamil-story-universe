# உரிமையாளர் வழிகாட்டி

- முதலில் பிரதான bot-இன் **Owner Panel** அல்லது HTTPS Mini App-இன் **Account → Owner Control Centre** திறக்கவும். Production owner, staff reviewer மற்றும் சோதனைக் கணக்குகள் வெவ்வேறு Telegram IDs ஆக இருக்க வேண்டும்.
- **New series** மூலம் வரைவை உருவாக்கி விநியோக உரிமையின் ஆதார reference-ஐ பதிவு செய்யவும். பின்னர் license-ஐ உறுதிப்படுத்தி, தமிழிலும் ஆங்கிலத்திலும் தெரிந்த மாற்றுப் பெயர்கள், ஆசிரியர், ஸ்டூடியோ, வகை, விளக்கம் மற்றும் கதை நிலையைச் சேர்க்கவும்.
- **Episodes & private storage** மூலம் story channel-ஐ இணைக்கவும். அங்கீகரிக்கப்பட்ட channel-இல் சரியான கதைப் பெயருடன் `கதையின் பெயர் - Episode 12` என்று அனுப்பவும். Owner private chat-இல் தேர்ந்தெடுத்த series-க்கு `Episode 12` என்ற caption போதும். MP3/M4A/MP4, உரிமை மற்றும் அளவு விதிகள் பொருந்தும்.
- **Import queue**-இல் pending, paused, review, copying, cancelled, stored ஆகிய நிலைகளைக் காணலாம். கதை மட்டத்திலோ அனைத்து Telegram imports-க்குமோ pause செய்யலாம். நகலெடுப்பு தொடங்காத பதிவுகளை cancel செய்யலாம். `copying` நிலையில் ஐந்து நிமிடங்களுக்கு மேல் இருந்தால் **Verify archive copy** பகுதியில் அங்கீகரிக்கப்பட்ட archive-இலிருந்து bot பெற்ற தனிப் பதிவின் message ID-ஐ உள்ளிடவும். கதை, episode, format மற்றும் checksum பொருந்தினால் அந்தப் பதிவையே catalogue-இல் இணைக்கும். Bot பெற்ற archive பதிவு கிடைக்காவிட்டால் operator reconciliation தேவை.
- உரிமை, விலை, playback, sale மற்றும் archive அமைப்புகள் தனித்தனியாகக் கிடைக்கும். தவறான episode-ஐ hide செய்யலாம். ஏற்கெனவே archive-இல் இருக்கும் சரியான replacement-ஐப் பதிவு செய்யலாம். பழைய பதிப்பை checksum மூலம் மீட்டமைக்கலாம்.
- **Payment reviews** பகுதியில் reviewer முதலில் உண்மையான Stars receipt-ஐச் சரிபார்க்க வேண்டும். உரிமையாளர் அடுத்த கட்டத்தில் அதனை approve செய்கிறார். **Stars refunds** தனி server flag செயல்பட்டால் மட்டுமே genuine receipt-க்கு refund கோரிக்கையை அனுப்பும். `Awaiting provider confirmation` தோன்றினால் provider ஆதாரத்தைப் பெறவும். **Reports**-இல் 1/7/30 நாள் reviewed Stars எண்ணிக்கைகள் கிடைக்கும்.
- Original episodes-க்கான கைமுறை உரை, script approval மற்றும் narration preview ஆகியவற்றுக்கு [Studio வழிகாட்டியை](AI_STUDIO_GUIDE.md) பார்க்கவும். சர்வர் மற்றும் backup செயலாக்கத்துக்கு [Oracle runbook](DEPLOYMENT.md) உள்ளது.

## Import recovery and action inbox

Open **Owner Control Centre → Import queue**. Use **Older imports** for the next 100 records and **Newest imports** to restart. The displayed time is the earliest download attempt in your device timezone. Temporary network failures get three further attempts after 1, 5 and 30 minutes, subject to pauses, worker polling and longer numeric HTTP Retry-After headers. An exhausted attempt goes to review. Correct the underlying source or network problem before using the manual retry. Never resubmit a copying item on a timeout. Verify independent archive evidence first.

**Action inbox** lists pending receipts at least 24 hours old, plans ending within seven days and rolling 1/7/30-day Stars totals. A plan means one customer and one exact grant scope. Refunds reduce the original activation period. These figures cannot establish INR settlement. In **Activity history**, check payment_verified, payment_activated and payment_held by order ID. A hold requires separate reconciliation.

## புதிய உரிமையாளர் வசதிகள்

- **Audience and campaigns** பகுதியில் செயலில் உள்ளவர்கள், அணுகல் காலாவதியானவர்கள், 30 நாட்களின் பிரபலக் கதைகள் மற்றும் மாதாந்திர ரூபாய் இலக்கு தெரியும். ரூபாய் வரவு அங்கீகரித்த இணையதள ஆர்டர்களைக் கணக்கிடுகிறது. வங்கியில் சேர்ந்த தொகையை தனியாகச் சரிபார்க்கவும்.
- **Storage and operational checks** பகுதியில் இடவசதி, காப்புப்பிரதி எடுக்கப்பட்ட நேரம், உறுதிப்படுத்தப்படாத அனுப்புதல்கள் தெரியும். உறுதி கிடைக்காத கோப்பையோ விளம்பரத்தையோ மீண்டும் அனுப்பாதீர்கள்.
- **Original Story Studio** பகுதியில் அத்தியாயம் உருவாக்குவதற்கு முன் கதைத் திட்டத்தைச் சேர்க்கலாம். ஒரு குரலை மாற்ற, முந்தைய ஒலிப்பதிவைச் சேமித்துவிட்டு வரைவுக்குத் திரும்பவும். உச்சரிப்பு, கதாபாத்திரங்கள் மற்றும் காலவரிசையைச் சரிபார்க்கவும்.
- **Website payments** பகுதியில் வழங்குநரின் பதிவைச் சரிபார்த்த பின் முதலில் நிர்வாகியும் பிறகு தனி உரிமையாளரும் ஒப்புதல் அளிக்க வேண்டும். வாடிக்கையாளரின் படத்தை மட்டும் வைத்து அனுமதி அளிக்க வேண்டாம்.

[தனிப்பட்ட சேமிப்பகம், வலைத்தளம், கட்டணங்கள் மற்றும் விளம்பர அமைப்பு](RC_GUIDE.md) · [கதை உருவாக்கம்](AI_STUDIO_GUIDE.md)

## விலை, சோதனைக் காலம் மற்றும் பரிசுகள்

**Account → Series pricing** பகுதியில் விலை நிர்ணய அனுமதியுள்ள நிர்வாகி இணையதள ரூபாய் விலையையும் Telegram Stars விலையையும் முன்மொழியலாம். **Owner Control Centre → Price proposals** பகுதியில் பழைய விலையுடன் ஒப்பிட்டு ஏற்கலாம் அல்லது நிராகரிக்கலாம். உரிமையாளர் நேரடியாக அமைக்கும் விலை உடனே பதிவாகும். ஏற்கெனவே நிறுத்தப்பட்ட திட்டம் விலை மாற்றத்தால் மீண்டும் செயல்படாது. 7, 30, 365 நாள் திட்டங்களும் காலவரம்பற்ற திட்டமும் உள்ளன.

**Trials and gifts** பகுதியில் தேவையான வசதியைச் சர்வரில் இயக்கிய பிறகு, ஒரு கணக்குக்கு ஒரு கதையில் ஒருமுறை மட்டும் 1 முதல் 7 நாட்கள் வரை இலவச அணுகல் வழங்கலாம். பரிசுக் குறியீடு ஒருமுறை மட்டுமே காட்டப்படும். அதை ஏழு நாட்களுக்குள் ஒரே ஒருவர் பயன்படுத்தலாம். பயன்படுத்தப்படாத குறியீட்டை ரத்து செய்யலாம். இலவச அணுகலும் பரிசும் வருவாயில் சேராது.

## இணையதள UPI வரவைச் சரிபார்ப்பது

1. **Account → Website payments → UPI review queue** அல்லது **Action inbox → UPI reviews** திறக்கவும். வாடிக்கையாளர் படத்தை **View screenshot** மூலம் பார்க்கவும்.
2. பெறுநரின் வங்கிக் கணக்கில் பணம் வந்துள்ளதா என்று தனியாகச் சரிபார்க்கவும். வங்கி காட்டும் பெறுநர், தொகை, 12 இலக்க UTR, ஆர்டர் குறிப்பு ஆகியவை பொருந்த வேண்டும். வங்கி ஆதாரம் இல்லாவிட்டால் **Hold** அழுத்திக் காரணத்தைத் தேர்ந்தெடுக்கவும். படத்தை மட்டும் நம்பி அனுமதிக்க வேண்டாம்.
3. நிர்வாகி **Verify bank credit** மூலம் வரவை உறுதிசெய்ய வேண்டும். அதன் பிறகு உரிமையாளர் தாமாகவே வங்கிப் பதிவையும் படத்தையும் மீண்டும் பார்த்து **Approve and activate** அழுத்த வேண்டும். ஒப்புதல்களுக்குப் பிறகே கதை திறக்கும்.
4. தெளிவான படமோ சரியான UTR-ஓ தேவைப்பட்டால் அதே ஆர்டரில் திருத்தம் கேட்கவும். புதிய QR வழங்கப்படாது. திருத்திய சான்றுக்கு இருவரும் மீண்டும் ஒப்புதல் அளிக்க வேண்டும்.
5. ஏற்கெனவே முழுத் தொகையையும் வங்கியில் திருப்பி அனுப்பிய பிறகே **Approved orders → Record completed refund** பயன்படுத்தவும். இது வங்கியில் பணம் அனுப்பாது. அணுகல் நீக்கப்பட்டு, அதே கதைக்குப் பின்னர் வாங்கிய சந்தாக்களின் காலம் மீண்டும் கணக்கிடப்படும்.

**Audience and campaigns** பகுதியில் இந்திய நேரப்படி இன்று, 7 நாட்கள், 30 நாட்கள் விற்பனை, மாத இலக்கு, UPI மற்றும் பிற இணையதள வருவாய் தனித்தனியாகக் கிடைக்கும். வங்கியில் வரவு சேர்ந்த தொகையைத் தனியே ஒப்பிடவும். [அமைப்புகள் மற்றும் தரவுப் பாதுகாப்பு](MANUAL_UPI.md)

## சேமிப்பு எச்சரிக்கைகள்

**Owner Control Centre → Audience and campaigns → Storage and operational checks** பகுதியில் தரவுத்தளம், Telegram தற்காலிக இடம், playback நகல்களின் பயன்பாடு ஆகியவற்றைப் பார்க்கலாம். சேமிப்பு நெருக்கடி வந்தால் இதில் எச்சரிக்கை தானாகத் திறக்கும். தனிப்பட்ட Telegram அறிவிப்புக்கான அமைப்பு இயல்பாக அணைக்கப்பட்டுள்ளது.

- `cache_quota` வந்தால் பயன்பாட்டில் உள்ள ஒலி அல்லது காணொளி முடியும்வரை காத்திருந்து மீண்டும் பாருங்கள். பழைய நகல்களைச் செயலி தானே அகற்றும்.
- `telegram`, `data`, `cache_disk` அல்லது `cleanup_failed` வந்தால் புதிய இறக்குமதியை இடைநிறுத்தி நிர்வாகியிடம் தெரிவிக்கவும். Telegram சேனல் பதிவுகளையோ Bot API கோப்புகளையோ கையால் நீக்க வேண்டாம்.
- காப்புநகலில் கதைகள், அணுகல் விவரங்கள், Telegram கோப்புகளுக்கான குறிப்புகள் இருக்கும். அசல் ஊடகங்கள் தொடர்ந்து கிடைக்கச் சேனலையும் அதே bot-இன் அணுகலையும் பாதுகாக்க வேண்டும். [சோதனை மற்றும் மீட்பு வழிகாட்டி](ORACLE_STAGING.md).
