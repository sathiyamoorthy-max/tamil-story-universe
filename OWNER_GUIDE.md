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
