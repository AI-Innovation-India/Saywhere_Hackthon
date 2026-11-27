# SayWhere on a real phone number

Anyone dials a normal number from any phone (keypad or smartphone, no app, no internet).
SayWhere answers, talks in Tamil / Hindi / English, and the pin appears live on the dashboard.

```
caller's phone ──call──> Vobiz number ──audio stream──> /phone/ws (this app)
                                                          │ noise-aware speech detection
                                                          │ Sarvam Saaras  (speech → text, 8 kHz phone audio)
                                                          │ SayWhere engine (same as the web demo)
                                                          │ Sarvam Bulbul  (text → natural Indian voice)
                                                          └─> back into the call  +  dashboard (/api/live)
```

## What you need (only you can do these)
1. **Sarvam API key**: sign up at dashboard.sarvam.ai → API keys. Put it in `.env` as `SARVAM_API_KEY=...`
2. **A Vobiz account and phone number** (vobiz.ai). Start the KYC tonight: it can take time.
   Use your OWN Vobiz account. A number "rented from Sarvam" goes to Sarvam's own agent builder,
   not to this app.
3. **A public address for your laptop** so Vobiz can reach it:
   `ngrok http 8000` → copy the `https://….ngrok-free.app` address into `.env` as `PUBLIC_URL=...`
   (free ngrok addresses change every restart; Railway gives a fixed one later).

## Connect
4. In Vobiz → Voice → Applications → create an application:
   - Answer URL: `PUBLIC_URL/phone/answer` (POST)
   - Hangup URL: `PUBLIC_URL/phone/hangup` (POST)
   - Attach your number to this application (required).
5. Run `run.bat`, open the dashboard, click **📞 Phone line**.
6. Dial the number from any phone. Talk. Watch the map.

## Make the voice sound human (optional .env settings)
- Listen to the voices in the Sarvam playground and pick a warm, calm one per language:
  `PHONE_SPEAKER_TA=...`, `PHONE_SPEAKER_HI=...`, `PHONE_SPEAKER_EN=...`
- `PHONE_TTS_MODEL=bulbul:v3` (default) or `bulbul:v4-flash` (more voices; v4 voice IDs look like `name_lang_style`)
- `PHONE_TTS_PACE=0.95` (slightly slow = calm; panicking callers need that)
- `PHONE_LANG=ta` greeting language (it switches automatically to the caller's language)

## Noise: what the code does
- Learns each call's background noise during the greeting, and only treats sound clearly above it as speech.
- Noisy line: waits longer for the caller to finish, and the AI can't be cut off by traffic.
- Tells the caller once: "lot of noise, hold the phone close and speak louder".
- Horn blasts (<0.25 s) ignored; a lorry roaring 12 s is re-learned as the new background.
- Saaras is trained on noisy 8 kHz Indian phone audio, so we do NOT add a noise filter before it
  (filters often hurt such models). Every location is read back and confirmed, so a mishearing
  gets caught.
- Limit: another person talking right next to the phone can still confuse it (needs a neural VAD).

## Test without a phone
`python -m pytest -q tests/test_phone.py` simulates quiet, traffic, horn and lorry calls end to end.
