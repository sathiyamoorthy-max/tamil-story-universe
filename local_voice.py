"""Isolated CPU speech preview. Install espeakng-loader in the Studio environment only."""
import ctypes as c
import io
import wave
import threading
from pathlib import Path

_lock=threading.Lock()
_engine=None
_callback=c.CFUNCTYPE(c.c_int,c.POINTER(c.c_short),c.c_int,c.c_void_p)


def speak(text,voice="female",emotion="calm",language="ta"):
    global _engine
    if not isinstance(text,str) or not 1<=len(text)<=300 or "\0" in text:
        raise ValueError("Invalid speech text")
    if language not in ("ta","hi","en") or voice not in ("female","male"):
        raise ValueError("Unknown preview voice")
    controls={"calm":(135,45),"urgent":(182,62),"question":(150,58),"sad":(122,35),
              "fear":(148,66),"joy":(160,64),"romantic":(132,55),"action":(175,48)}
    if emotion not in controls:raise ValueError("Unknown emotion")
    with _lock:
        if _engine is None:
            import espeakng_loader as loader
            lib=loader.load_library()
            rate=lib.espeak_Initialize(2,0,str(Path(loader.get_data_path()).parent).encode(),0)
            if rate<8000:raise ValueError("Speech backend unavailable")
            _engine=lib,rate
        lib,rate=_engine
        if lib.espeak_SetVoiceByName((language+("+f3" if voice=="female" else "+m3")).encode()):
            raise ValueError("Missing speech voice")
        speed,pitch=controls[emotion]
        lib.espeak_SetParameter(1,speed,0)
        lib.espeak_SetParameter(3,pitch,0)
        samples=bytearray()
        @_callback
        def collect(data,count,events):
            if data and count:samples.extend(c.string_at(data,count*2))
            return int(len(samples)>16*1024*1024)
        lib.espeak_SetSynthCallback(collect)
        raw=text.encode("utf-8")
        if lib.espeak_Synth(raw,c.c_size_t(len(raw)+1),0,1,0,1,None,None) or not samples:
            raise ValueError("Synthesis failed")
        buffer=io.BytesIO()
        with wave.open(buffer,"wb") as out:
            out.setparams((1,2,rate,0,"NONE","PCM"))
            out.writeframes(samples)
        return buffer.getvalue()
