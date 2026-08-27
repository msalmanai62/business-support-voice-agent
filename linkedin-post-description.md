# AI Business Support Voice Agent

---

#AI Voice Agent for Business Support Automation

I recently built a production-ready AI voice agent system  — an end-to-end solution that enables businesses to automate customer support through both phone calls and website voice sessions.

This isn't just a demo or prototype. It's a fully deployed system running on AWS EC2 with real telephony integration, a knowledge base, consultation scheduling, and a management dashboard — all in one platform.

Check it here: https://codingtron.wetranscript.com
Click on the bubble in the bottom right corner and wait for agent to speak.

Example questions:
- hey what's up?
- which services do you provide?
- what are your core expertise?
- what are your business hours?

#BusinessSupportVoiceAgent #AIVoiceAgent #ConversationalAI #GenerativeAI #AWSBedrock #AmazonNovaSonic
#LiveKit #FastAPI #Python #PostgreSQL #Redis #Pinecone #RAG
#VoiceAI #BusinessAutomation #CustomerSupport #SIPTelephony #WebRTC
#Docker #EC2 #AWS #ProductionAI #MLEngineering #AIAgent
#TechStartup #AIForBusiness #DigitalTransformation #AgenticAI


---

## The Business Problems It Solves

Most small and mid-sized businesses lose customers simply because no one was available to answer the phone — after hours, during peak times, or on weekends. Here's what this system directly addresses:

| Business Problem                            | Solution                                                       |
|---------------------------------------------|----------------------------------------------------------------|
| Missed calls = missed revenue               | Every call answered instantly, 24/7, without human staffing   |
| High cost of support staff                  | Automates routine queries, reducing team workload              |
| Inconsistent customer experience            | AI provides accurate, professional responses every time        |
| No visibility into customer interactions    | Full call history, transcripts, and analytics dashboard        |
| Difficult appointment / consultation booking| AI books, reschedules, and cancels consultations by voice      |
| Scaling support without scaling headcount   | Handles multiple concurrent calls simultaneously               |
| No website voice assistant option           | Embeddable WebRTC widget for browser-based voice sessions      |

---

## Core Features

### Voice Agent Capabilities
- **Handles Inbound & Outbound Phone Calls** via SIP telephony (LiveKit Phone Numbers and Twillio SIP trunk)
- **Browser-based Voice Sessions** — embeddable widget for any website via WebRTC
- **RAG-powered Q&A** — answers customer questions from a business knowledge base (PDFs, docs, FAQs)
- **Seamless Human Transfer** — escalates to a live human agent when needed (phone channel)


### Consultation Scheduling (Voice-Driven)
- Book, reschedule, and cancel consultations entirely by voice during a live call
- Real-time availability checking against business hours, holidays, and existing bookings
- Smart slot-finding — suggests nearest available slots around preferred times
- Multi-timezone support for distributed customer bases
- Unique consultation IDs for tracking and management

### Management Dashboard & REST API
- Web-based dashboard for call history, consultation calendar, and system health
- Full REST API (FastAPI + Swagger UI) for all operations
- Knowledge base document management — upload PDFs/TXT/Markdown, manage chunks
- Audit trail logging for compliance and debugging
- Kill Switch — emergency system disable via Redis (stops all agents instantly)

---

## System Architecture

```
                ┌─────────────────────────────────────────────────────────────────────┐
                │                         CLIENT CHANNELS                             │
                │   [Phone / SIP Trunk]          [Website / Browser WebRTC Widget]    │
                └────────────┬───────────────────────────────┬────────────────────────┘
                             │                               │
                             ▼                               ▼
                ┌────────────────────────────────────────────────────────────────────┐
                │                     LIVEKIT CLOUD / SIP                            │
                │              (Telephony Routing + WebRTC Signaling)                │
                └───────────────────────────┬────────────────────────────────────────┘
                                            │
                                            ▼
                ┌────────────────────────────────────────────────────────────────────┐
                │                    VOICE AGENT (Python)                            │
                │  ┌─────────────────────┐    ┌─────────────────────────────────┐    │
                │  │  Amazon Nova        │    │        Function Tools           │    │
                │  │  Sonic v2           │    │  rag_query | transfer_call      │    │
                │  │  Realtime Model     │    │  schedule_consultation          │    │
                │  │  (AWS Bedrock)      │    │  check_availability             │    │
                │  └─────────────────────┘    │  find_available_slots           │    │
                │  ┌─────────────────────┐    │  update/cancel consultation     │    │
                │  │  Pinecone (RAG)     │    │  add_to_dnc | end_call          │    │
                │  │  Vector Knowledge   │    └─────────────────────────────────┘    │
                │  └─────────────────────┘                                           │
                └───────────────────────────┬────────────────────────────────────────┘
                                            │
                             ┌──────────────┼──────────────┐
                             ▼              ▼              ▼
                    ┌──────────────┐ ┌────────────┐ ┌───────────────┐
                    │  PostgreSQL  │ │   Redis    │ │  FastAPI App  │
                    │  Database    │ │ Kill Switch│ │  + Dashboard  │
                    │              │ │            │ │               │
                    └──────────────┘ └────────────┘ └───────────────┘
```

---

## Technology Stack

```
┌────────────────────────────┬─────────────────────────────────────┐
│ Voice AI Framework         │ LiveKit Agents (Python)             │
│ Realtime AI Model          │ Amazon Nova Sonic v2 (AWS Bedrock)  │
│ Telephony / WebRTC         │ LiveKit SIP + LiveKit WebRTC        │
│ API Framework              │ FastAPI + Uvicorn / Gunicorn        │
│ Database                   │ PostgreSQL 16                       │
│ ORM & Migrations           │ SQLAlchemy 2.0 (Async) + Alembic    │
│ Cache & Kill Switch        │ Redis 7 (Async)                     │
│ Vector Database (RAG)      │ Pinecone 5.x                        │
│ Embeddings                 │ Bedrock amazon.titan-embed-text     │
│ Document Processing        │ PyPDF + LangChain                   │
│ Package Manager            │ UV (Python 3.12+)                   │
│ Containerization           │ Docker + Docker Compose             │
│ Server                     │ AWS EC2 (Ubuntu)                    │
└────────────────────────────┴─────────────────────────────────────┘
```

---

## Deployment Architecture

The system runs on an **AWS EC2 Ubuntu server** with a clean split between containerized services and OS-managed processes.

### Docker Compose — Infrastructure Services

The **FastAPI app**, **PostgreSQL**, and **Redis** run together via Docker Compose:

```
docker-compose.yml
┌──────────────────────────────────────────────────────────┐
│                    Docker Network                        │
│  ┌──────────────┐  ┌────────────┐  ┌──────────────────┐ │
│  │ PostgreSQL16 │  │  Redis 7   │  │   FastAPI App    │ │
│  │  Port: 5432  │  │ Port: 6379 │  │   Port: 8000     │ │
│  │  persistent  │  │ kill switch│  │  REST API +      │ │
│  │  volume      │  │ + cache    │  │  Web Dashboard   │ │
│  └──────────────┘  └────────────┘  └──────────────────┘ │
└──────────────────────────────────────────────────────────┘
```

- **Dockerfile (FastAPI)**: Python 3.12 slim + UV package manager + Gunicorn/Uvicorn workers
- All services with `restart: always`, health checks, and persistent volumes

### Systemd Unit Services — Voice Agent & Widget

The **Voice Agent** and **embed widget** are deployed as **Linux systemd unit services**:

```
EC2 Ubuntu Server
├── systemd: voice-agent.service    ← LiveKit voice agent (Python)
├── systemd: embed-widget.service   ← Frontend WebRTC widget server
└── docker-compose:
    ├── voice_agent_db              ← PostgreSQL 16
    ├── voice_agent_redis           ← Redis 7
    └── voice_agent_fastapi         ← FastAPI app (port 8000)
```

Using systemd for the agent provides: auto-start on boot, crash recovery (`Restart=always`),
unified logging via `journalctl`, and independent lifecycle from Docker-managed services.

---

---

## 🔑 Key Technical Highlights

- **Amazon Nova Sonic v2** — AWS Bedrock realtime speech-to-speech model with built-in VAD and turn detection; no separate STT/TTS pipeline needed
- **RAG Pipeline** — Documents chunked, embedded, and stored in Pinecone; retrieved semantically during live calls for grounded answers
- **Async-first Architecture** — SQLAlchemy async sessions, asyncpg driver, full async/await for high concurrency
- **Multi-channel Intelligence** — Agent auto-detects phone vs. web session at runtime and adjusts behavior accordingly
- **Consultation Scheduling** — Book, reschedule, and cancel consultations entirely by voice during a live call
- **Complete Audit Trail** — Every system event logged for compliance, debugging, and business analytics

---

## 💬 Hashtags

#BusinessSupportVoiceAgent #AIVoiceAgent #ConversationalAI #GenerativeAI #AWSBedrock #AmazonNovaSonic
#LiveKit #FastAPI #Python #PostgreSQL #Redis #Pinecone #RAG
#VoiceAI #BusinessAutomation #CustomerSupport #SIPTelephony #WebRTC
#Docker #EC2 #AWS #ProductionAI #MLEngineering #AIAgent
#TechStartup #AIForBusiness #DigitalTransformation #AgenticAI



## Simple Dashboard Screenshots

1. **Dashboard**
![Dashboard](images/1.png)

2. **Calls List**
![Dashboard](images/2.png)

3. **Call Details**
![Dashboard](images/3.png)

4. **Consultations**
![Dashboard](images/4.png)
