# Fish Speech voice-clone references

Drop voice-clone reference audio here, then point a character at it in
`config/characters.json`.

## How it works

Fish Speech (S2) clones a voice via in-context learning: it needs a short
reference clip **and** the exact transcript of that clip. The backend reads the
audio file, base64-encodes it, and sends it inline with every TTS request as a
`references` entry — no pre-registration on the Fish Speech server required.

## Add a cloned voice

1. Record/obtain a clean sample of the target voice:
   - ~10–30 seconds, single speaker, minimal background noise/music
   - WAV or MP3
2. Save it in this directory, e.g. `my_voice.wav`.
3. In `config/characters.json`, set the character's TTS provider to
   `fish_speech` and add `reference_audio` + `reference_text`:

   ```json
   "fish_clone": {
     "name": "Fish Clone",
     "voice": "default",
     "tts_provider": "fish_speech",
     "reference_audio": "my_voice.wav",
     "reference_text": "exact transcript of my_voice.wav, word for word",
     "system_prompt": "..."
   }
   ```

   - `reference_audio` may be a filename (resolved relative to this directory)
     or an absolute path.
   - `reference_text` must match what is actually spoken in the clip — accuracy
     here strongly affects clone quality.
4. Restart the backend and select the character.

If `reference_audio` is missing or unreadable, the backend logs a warning and
falls back to `reference_id` (the `voice` field) or the default voice.
