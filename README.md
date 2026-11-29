# VoiceBridge

**Accessible multilingual communication for individuals, families and caregivers. Speak, type, translate and connect in your own language.**

[Live prototype](https://voicebridgesolutions.streamlit.app/)

## Problem and solution
People with speech difficulties, age-related limitations or language barriers may struggle to communicate everyday needs. VoiceBridge provides private two-way conversations, quick pictogram requests, text, original voice recordings and caregiver groups.

## Run with Docker
Prerequisites: Docker with Compose and internet access for the initial build.

```sh
docker compose up --build
```

Open http://localhost:3000. No API key or .env file is required for core startup. Stop with Ctrl+C, or `docker compose down` from another terminal.

## Evaluator walkthrough

Prepared for the Scaler × Wispr Flow Hackathon (Streamlit edition).
1. Open the app in two independent browser sessions (one may be incognito).
2. Choose caregiver in one session and create a connection code.
3. Choose assistance in the other session and enter the code within three minutes.
4. Select a quick phrase or type a message, then send it.
5. Read, listen, acknowledge and reply from the caregiver session.
6. Try original voice recording and playback, or select a preferred language for incoming text translation.
7. Try creating a care group with multiple people. Each receiver has a separate conversation.

Either role can initiate a connection. For local Docker testing, open http://localhost:3000 in two independent browser sessions on the same computer. For another device on the same Wi-Fi, open http://<host-computer-LAN-IP>:3000 on both devices (allow TCP port 3000 through the host firewall if needed). Invitations use the current request host by default; localhost links cannot be opened on another device. Enter codes manually if needed. Microphone recording on LAN HTTP may be blocked by browser secure-context rules; use localhost or HTTPS for voice recording.

## Wispr Flow
Focus the message field and activate Flow on a supported device. Review the inserted text before sending. Integration is device-level dictation, not a direct Wispr API. Typing and quick phrases remain available without Flow.

## Dependencies and fallback
- Python, Streamlit and SQLite: core application and local storage.
- Browser speech synthesis and microphone: device-dependent playback and recording.
- Experimental external text translation: internet required; original text remains available if translation fails.
- Recorded speech uses the hosted VoiceBridge AI endpoint with local Faster Whisper fallback. No API key is required for startup.
- Optional environment variables: `VOICEBRIDGE_PUBLIC_URL` overrides the invitation base URL; `VOICEBRIDGE_AI_URL` overrides the hosted AI endpoint; `VOICEBRIDGE_DB` sets the SQLite path (Docker sets `/data/voicebridge.sqlite`).

## Safety and prototype limitations
Use synthetic demonstration data only. Not a clinical or emergency service. Translation can be inaccurate. Connection codes are bearer credentials; share privately. Hosted SQLite data may reset. Production authentication, retention controls and clinical validation are outside this prototype.

## Repository layout
- `streamlit_app.py`: primary application.
- `Dockerfile`, `docker-compose.yml`: container launch configuration.
- `requirements.txt`: Python dependencies.
- `.github/workflows/`: verification and runner diagnostics.
- Legacy JavaScript files are retained but are not the primary Docker entrypoint.

## Verification status
Docker startup configuration is present. GitHub-hosted diagnostic jobs failed before recording execution steps on Ubuntu and Windows; Docker runtime verification is still pending. Do not interpret the diagnostic failure as a successful application test.

## Provenance
Existing VoiceBridge hackathon prototype and subsequent Streamlit adaptation. Pre-hackathon code must not be counted toward originality requirements. Organizer starter-template compliance and eligibility require confirmation.


### Recorded speech update
Recorded audio can now be transcribed using Faster Whisper tiny (CPU/int8), without an API key. First use requires internet access to download model weights and sufficient memory. Wispr Flow remains the device dictation option. Translation still uses the experimental external translation endpoint; translated speech uses gTTS with browser speech synthesis fallback. End-to-end device tests and Docker verification remain pending.
