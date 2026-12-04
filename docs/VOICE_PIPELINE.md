# Voice Pipeline: Eight Stages

**Status:** Verified against `voice-service/app/agent/entrypoint.py`,
`ai-gateway/app/api/v1/voice.py`, and `ai-gateway/app/orchestration/`.

The earlier "7-stage" count merged two distinct responsibilities inside the AI
Gateway — understanding the request and executing an authorized tool. Splitting
those gives eight stages. The voice-service itself performs only audio I/O; all
business reasoning and execution happen in the AI Gateway and backend.

| # | Stage | Component | Where |
|---|---|---|---|
| 1 | Speech capture | LiveKit WebRTC room audio | `voice-service/app/agent/entrypoint.py` (`entrypoint`, `AgentSession`) |
| 2 | Voice activity detection | Silero VAD | `entrypoint.py` (`silero.VAD.load`) |
| 3 | Speech-to-text | Deepgram, Groq Whisper, or AssemblyAI | `entrypoint.py` (`_create_stt`) |
| 4 | Intent + context + entity resolution | AI Gateway voice processor; normalizes business/org context | `ai-gateway/app/api/v1/voice.py` (`process_voice`), `app/orchestration/` |
| 5 | Tool authorization + execution | Master orchestrator selects a tool; backend enforces RBAC and performs the write/read | `app/orchestration/agent_router.py`, `app/agents/base_executor.py`, backend REST/gRPC |
| 6 | Response synthesis + safety | Response text, `EXECUTED` stage gate, premature-confirmation guard, technical-leak sanitizer | `voice.py` (`stage`), `entrypoint.py` (`sanitize_for_voice`) |
| 7 | Text-to-speech | ElevenLabs, Deepgram, Cartesia, or Groq | `entrypoint.py` (`_create_tts`) |
| 8 | Audio streaming | LiveKit output track back to the user | `entrypoint.py` (`AgentSession`) |

## Stage boundaries

- **Stages 1–3** are audio-only and stateless per utterance.
- **Stage 4** decides *what* the user wants. It resolves organization/user/business
  context and produces the intent/tool choice. It does **not** mutate data.
- **Stage 5** is the only stage allowed to change financial state. Backend RBAC
  (`@PreAuthorize`) is the final authority; the AI Gateway cannot bypass it.
- **Stage 6** converts the tool result into speech-safe text. A response is only
  phrased as a completed action when the gateway reports `EXECUTED`; otherwise
  the confirmation guard keeps the reply in `COLLECTING`/`CONFIRMING` language.
- **Stages 7–8** are audio-only again and never see raw tool payloads.

## Voice guards

| Guard | Effect |
|---|---|
| Premature confirmation guard | No "created/paid/done" wording unless the execution stage confirms success |
| STT confidence gate | Drops low-confidence transcriptions (< 0.7) |
| Turn debouncing | 600 ms silence before processing |
| Utterance buffering | 2 s flush timer for incomplete utterances |
| Technical-leak sanitizer | Strips stack traces, provider names, and internal IDs from speech |

## Claim hygiene

- Say **"eight-stage voice pipeline"** and enumerate stages 1–8 as above.
- Do not describe the voice-service as doing intent classification or database
  work; it does audio I/O plus sanitization.
- Latency claims must be measured per deployment; the pipeline is network-bound
  by STT, the gateway LLM/tool call, and TTS.
