# J.A.R.V.I.S. — Autonomous Cross-Device AI Assistant

![Python](https://img.shields.io/badge/Python-3.14-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Gemini API](https://img.shields.io/badge/Google%20Gemini-AI%20Core-4285F4?style=for-the-badge&logo=google&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Android-0078D6?style=for-the-badge&logo=windows&logoColor=white)
![SQLite](https://img.shields.io/badge/Memory-SQLite3-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Tailscale](https://img.shields.io/badge/Mesh%20VPN-Tailscale-242424?style=for-the-badge&logo=tailscale&logoColor=white)

An autonomous, cross-device **J.A.R.V.I.S.** desktop and mobile assistant built in Python. Powered by Google Gemini function calling, offline wake-word detection (`Hey Jarvis`), British neural speech synthesis (`en-GB-RyanNeural`), real-time screen vision, persistent SQLite memory, and an encrypted Tailscale + MacroDroid bridge connecting Windows and Android.

---

## System Architecture

```mermaid
flowchart TD
    subgraph Triggers["Multi-Modal Input Triggers"]
        WW["Offline Wake Word ('Hey Jarvis')"]
        HK["Global Hotkey (Alt + J)"]
        PH["Android Phone (MacroDroid via Tailscale)"]
    end

    subgraph Core["J.A.R.V.I.S. Core Engine (Windows)"]
        ORCH["Gemini Autonomous Brain (brain.py)"]
        TTS["British Butler Voice + Music Ducking (voice.py)"]
        DB[("SQLite Memory & Tasks (data/jarvis.db)")]
        WATCH["Proactive Background Watcher (watcher.py)"]
    end

    subgraph Tools["Autonomous Execution Layer"]
        SYS["Apps, Media, Brightness & System Control"]
        VIS["Screen Vision & OCR Analysis"]
        CODE["Autonomous File & Script Runner"]
        BRIDGE["Flask Phone Bridge (:5050)"]
    end

    WW --> ORCH
    HK --> ORCH
    PH --> BRIDGE --> ORCH
    ORCH <--> DB
    ORCH --> SYS
    ORCH --> VIS
    ORCH --> CODE
    ORCH --> TTS
    WATCH --> DB
    WATCH --> TTS
    WATCH --> BRIDGE