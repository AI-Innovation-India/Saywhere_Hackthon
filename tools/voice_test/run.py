import asyncio, json, glob, os, re, subprocess, time, sys
from playwright.async_api import async_playwright
APP=sys.argv[1]; PORT=sys.argv[2]
os.chdir(os.path.dirname(os.path.abspath(__file__)))
meta=json.load(open("meta.json"))
async def one(pw, name):
    b=await pw.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=[
        "--use-fake-ui-for-media-stream","--use-fake-device-for-media-stream",
        f"--use-file-for-fake-audio-capture={os.path.abspath(name)}.wav%noloop","--autoplay-policy=no-user-gesture-required"])
    p=await (await b.new_context()).new_page()
    await p.goto(f"http://localhost:{PORT}/"); await p.wait_for_timeout(2500)
    before=set(glob.glob(f"{APP}/logs/*/*.log"))
    await p.click("#btn-call"); await p.wait_for_timeout(int(meta[name]["total"]*1000)+3000)
    await b.close()
    new=[f for f in glob.glob(f"{APP}/logs/*/*.log") if f not in before]
    txt=open(sorted(new)[-1]).read() if new else ""
    cs=re.search(r"^(\S+) .*CALL_START",txt,re.M); re_=re.search(r"^(\S+) .*SARVAM_REC_END(.*)$",txt,re.M)
    if not (cs and re_): return name, None, txt[-400:]
    t=lambda s: sum(float(x)*m for x,m in zip(s.split(":"),(3600,60,1)))
    return name, round(t(re_.group(1))-t(cs.group(1)),2), re_.group(2).strip()
async def main():
    async with async_playwright() as pw:
        for name in meta:
            n,end,info=await one(pw,name)
            se=meta[name]["speech_end"]
            d=lambda k: (int(re.search(k+r"=(\d+)",info).group(1)) if info and re.search(k+r"=(\d+)",info) else -1)
            fv,lc,ms=d("first_voice_ms"),d("last_caller_ms"),d(" ms")
            dur=round(se-3.0,1)
            print(f"{n:26s} speech {dur}s | heard caller {fv/1000:.1f}->{lc/1000:.1f}s ({(lc-fv)/1000:.1f}s) | turn ended {ms/1000:.1f}s = {(ms-lc)/1000:.1f}s after caller's last word | {re.search(r'why=\S+',info).group(0) if info else ''} far={d('far_voice_ms')}")
asyncio.run(main())
