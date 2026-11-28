"""Voice test for turn-taking: real Chrome, a fake microphone playing speech files.
Run: python tools/voice_test/make_audio.py (needs espeak-ng, ffmpeg) then start the app with SARVAM_API_KEY=dummy
and run python tools/voice_test/run.py <app folder> <port> (needs playwright + Chrome).
Checks when SayWhere decides the caller has finished: long pauses, fan noise, a bystander, trailing off."""
import numpy as np, subprocess, wave, json, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
SR=48000
def tts(text, voice, name):
    subprocess.run(["espeak-ng","-v",voice,"-s","150","-w",f"{name}_raw.wav",text],check=True)
    subprocess.run(["ffmpeg","-y","-loglevel","error","-i",f"{name}_raw.wav","-ar",str(SR),"-ac","1",f"{name}.wav"],check=True)
    with wave.open(f"{name}.wav") as w: a=np.frombuffer(w.readframes(w.getnframes()),np.int16).astype(np.float32)/32768
    a=a/ (np.abs(a).max()+1e-9) * 0.5        # caller close to the mic: loud
    return a
def sil(s): return np.zeros(int(SR*s),np.float32)
rng=np.random.default_rng(1)
def fan(s, level=0.02):
    w=rng.standard_normal(int(SR*s)).astype(np.float32)
    b=np.convolve(w,np.ones(30)/30,mode="same")   # low-pass hum-ish
    return b/np.abs(b).std()*level
def save(name, parts):
    a=np.concatenate(parts); a=np.clip(a,-1,1)
    with wave.open(name+".wav","wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((a*32767).astype(np.int16).tobytes())
    return len(a)/SR
yes=tts("aama, correct","ta","yes")
s1=tts("I am near Velachery bus stop","en","s1")
s2=tts("an old man fell down near the gate","en","s2")
by=tts("hey what happened there, call someone, move the bike, where is the auto stand, I don't know","en","by")*0.15
lead=3.0
meta={}
def mark(name, parts, speech_end):
    total=save(name, parts); meta[name]={"speech_end":speech_end,"total":total}
L=lambda a: len(a)/SR
mark("A_short_yes", [sil(lead), yes, sil(14)], lead+L(yes))
mark("B_long_with_2s_pause", [sil(lead), s1, sil(2.0), s2, sil(14)], lead+L(s1)+2.0+L(s2))
mark("C_speech_then_fan", [sil(lead), s1, fan(16)], lead+L(s1))
mk=np.concatenate([by]*4)
mark("D_speech_then_bystander", [sil(lead), s1, mk[:int(SR*16)]], lead+L(s1))
f=fan(lead+L(s1)+14); f[int(SR*lead):int(SR*lead)+len(s1)]+=s1
mark("E_fan_throughout", [f], lead+L(s1))
q=s2.copy(); q[len(q)//2:]*=0.3          # caller trails off ~10 dB quieter
mark("F_trailing_off", [sil(lead), s1, sil(0.8), q, sil(14)], lead+L(s1)+0.8+L(q))
json.dump(meta,open("meta.json","w"),indent=1); print(json.dumps(meta,indent=1))
