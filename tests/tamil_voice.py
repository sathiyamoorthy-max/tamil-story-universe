"""Opt-in real text synthesis preview using espeakng-loader. No neural quality claim."""
import hashlib,json,os,resource,subprocess,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,dict(STUDIO_ROOT=tmp,
        STUDIO_TTS_ENGINE="espeak",STUDIO_VOICE_SPEED="1.3",STUDIO_LANGUAGE="ta",
        STUDIO_BGM_TRACK="pad.wav",STUDIO_BGM_RIGHTS_CONFIRMED="true",STUDIO_SFX_ENABLED="true",
        STUDIO_ASR_URL="",STUDIO_CONTINUITY_QA="false",STUDIO_PUBLISH_ENABLED="false"),clear=False):
    import studio,universe
    from local_voice import speak
    start=time.monotonic()
    for voice in ["female","male"]:
        audio=speak("அலைகள் ஓய்ந்ததும் கடற்கரையில் ஒரு சிறிய படகு தெரிந்தது.",voice)
        print(voice,len(audio),hashlib.sha256(audio).hexdigest()[:12])
    for folder,hz in [("licensed_music",180),("licensed_sfx",680)]:
        path=studio.ROOT/folder
        path.mkdir()
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"sine=frequency={hz}:duration=2",str(path/"pad.wav")],check=True)
    (path/"rules.json").write_text(json.dumps([dict(file="pad.wav",keyword="மோதிரம்",rights_confirmed=True,gain=.05)]))
    text="""நிலா படகை நோக்கி ஓடினாள். “இங்கே யார் இருக்கிறார்கள்?” அலைகளின் சத்தம் மட்டும் கேட்டது. திடீரென்று கடலிலிருந்து ஒரு குரல் எழுந்தது. “நிலா, உன்னிடம் இருக்கும் சாவியை எடு!” """
    text+="மோதிரம் மணலில் மின்னியது. அந்த இரவில் அவள் கேட்ட கதைகளை நினைத்துப் பார்த்தாள். ஆற்றங்கரையில் இருந்த பழைய மரத்தின் கீழே மின்னிய விளக்கை அவளால் மறக்க முடியவில்லை. "*74
    job=studio.queue("மணல் கடிகாரம்","கடற்கரையில் மறைந்திருந்த ஒரு படகின் பயண வரலாறு",1,text,"original QA")
    universe.save(job,{"day":1,"characters":{"நிலா":"மீனவர்","முத்து":"ஆசிரியர்"},"cast":{"நிலா":"female","முத்து":"male"},"dialogue":[["நிலா","question"],["முத்து","urgent"]]})
    speech=studio.speech
    def interrupt(*args):
        if (job/"part-0001.wav").exists():raise TimeoutError()
        return speech(*args)
    with patch.object(studio,"speech",side_effect=interrupt):
        try:studio.process(job)
        except TimeoutError:pass
    first=job/"part-0000.wav"
    stamp=first.stat().st_mtime_ns
    with patch.object(studio.studio_sfx,"mix",wraps=studio.studio_sfx.mix) as mix:
        studio.process(job)
        assert mix.called
    assert first.stat().st_mtime_ns==stamp
    seconds=studio.job_details(job)["duration_seconds"]
    assert seconds>=600 and (job/"draft.srt").is_file()
    print("duration",seconds,"chunks",len(list(job.glob("part-*.wav"))),"seconds",time.monotonic()-start,
          "rss_kib",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    print("m4a bytes",studio.export_m4a(job).stat().st_size)
