# Latency Optimization Guide

## Current Optimizations Applied

### 1. VAD Turn Detection Settings (agent.py:377-382)
**Optimized for faster response:**
```python
turn_detection=TurnDetection(
    type="server_vad",
    threshold=0.5,
    prefix_padding_ms=300,  # Reduced from 400ms
    silence_duration_ms=500,  # Reduced from 700ms
)
```

**Impact:**
- `prefix_padding_ms`: 300ms → Faster detection of speech start
- `silence_duration_ms`: 500ms → Quicker turn completion detection
- **Total savings: ~300ms per turn**

### 2. Removed Duplicate Session End Callback
**Before:** `on_session_end()` called twice (shutdown callback + explicit call)
**After:** Called once only after call ends

**Impact:** No impact on conversational latency (happens after call), but faster outcome processing

### 3. Using OpenAI Realtime API
**Current model:** `gpt-4o-realtime-preview-2024-12-17`
- Audio-in/audio-out (no STT/TTS overhead)
- Streaming responses
- Lower latency than STT→LLM→TTS pipeline

## Latency Measurement Formula (from LiveKit docs)

```python
total_latency = eou.end_of_utterance_delay + llm.ttft + tts.ttfb
```

Where:
- **eou.end_of_utterance_delay**: Time from speech end to turn completion (affected by VAD settings)
- **llm.ttft**: Time to first token from LLM
- **tts.ttfb**: Time to first byte from TTS (N/A for Realtime API)

## Additional Optimization Options

### A. Further Reduce VAD Timings (Aggressive)
```python
turn_detection=TurnDetection(
    type="server_vad",
    threshold=0.5,
    prefix_padding_ms=200,  # More aggressive
    silence_duration_ms=400,  # More aggressive
)
```

**Trade-off:** May cause more interruptions or cut off slow speakers

### B. Use Client-Side VAD (Lowest Latency)
```python
turn_detection=TurnDetection(
    type="client_vad",  # Runs on client side
)
```

**Benefit:** Eliminates network round-trip for VAD
**Trade-off:** Less control, client-dependent

### C. Enable Prompt Caching (OpenAI)
The system instructions are repeated on every turn. Enable prompt caching to reduce LLM processing time:

```python
# Add to system instructions
instructions = f"""
{GLOBAL_RULES}
...
"""
# OpenAI automatically caches prompts > 1024 tokens
```

**Impact:** Reduces `llm.ttft` by ~50% on subsequent turns

### D. Optimize Audio Settings
Current: `sample_rate=16000`

Consider:
```python
room_options=room_io.RoomOptions(
    audio_input=room_io.AudioInputOptions(
        sample_rate=16000,  # Keep at 16kHz (good balance)
    ),
    audio_output=room_io.AudioOutputOptions(
        sample_rate=24000,  # Match Realtime API output
    )
)
```

### E. Monitor Metrics in Production
Add metrics collection to identify bottlenecks:

```python
@session.on("metrics_collected")
def _on_metrics_collected(ev: MetricsCollectedEvent):
    metrics.log_metrics(ev.metrics)
    
    # Log specific latency metrics
    if hasattr(ev.metrics, 'end_of_utterance_delay'):
        logger.info(f"EOU delay: {ev.metrics.end_of_utterance_delay}ms")
    if hasattr(ev.metrics, 'ttft'):
        logger.info(f"LLM TTFT: {ev.metrics.ttft}ms")
```

## Latency Benchmarks (Target)

| Metric | Current | Target | Excellent |
|--------|---------|--------|-----------|
| End-of-utterance delay | ~500ms | <400ms | <300ms |
| LLM TTFT | ~200-400ms | <300ms | <200ms |
| **Total latency** | **~700-900ms** | **<700ms** | **<500ms** |

## What NOT to Optimize

1. **Transcript capture** - Happens after call ends (no impact on conversation)
2. **Outcome generation** - Happens after call ends (no impact on conversation)
3. **Database writes** - Async, non-blocking (no impact on conversation)

## Testing Latency

Use LiveKit's built-in metrics:

```python
# In agent.py, add after session.start()
@session.on("metrics_collected")
def log_latency(ev):
    if hasattr(ev.metrics, 'e2e_latency'):
        logger.info(f"E2E Latency: {ev.metrics.e2e_latency}ms")
```

Then monitor logs during test calls to measure actual latency.

## Current Status

✅ **Applied Optimizations:**
- VAD settings optimized (300ms + 500ms)
- Removed duplicate session end callback
- Using Realtime API (audio-in/audio-out)
- Proper async flow (no blocking operations)

⚠️ **Potential Further Improvements:**
- Enable prompt caching (requires OpenAI API update)
- Add metrics monitoring for production
- Consider client-side VAD for ultra-low latency

## Recommendation

**Current settings are well-optimized for healthcare conversations.** The 500ms silence duration prevents cutting off patients who pause while thinking. If latency is still an issue:

1. **First:** Add metrics monitoring to identify the actual bottleneck
2. **Then:** Adjust VAD settings based on real data
3. **Finally:** Consider prompt caching if LLM TTFT is the issue

**Do not go below 400ms silence duration** for healthcare use cases - patients may speak slowly or pause to think.
