import { useCallback, useEffect, useRef, useState } from "react";

export type ConnectionState = "disconnected" | "connecting" | "connected";
export type ListeningState = "idle" | "listening" | "processing" | "speaking";

interface Message {
  role: "user" | "assistant";
  text: string;
  streaming?: boolean;
  interrupted?: boolean;
}

export interface PromptInfo {
  text: string;
  default: string;
  overridden: boolean;
}

interface UseVoiceReturn {
  connectionState: ConnectionState;
  listeningState: ListeningState;
  messages: Message[];
  error: string | null;
  connect: () => void;
  disconnect: () => void;
  sendJson: (data: unknown) => void;
  sendText: (text: string) => void;
  stop: () => void;
  prompt: PromptInfo | null;
  setPrompt: (text: string | null) => void;
  bargeIn: boolean;
  setBargeIn: (enabled: boolean) => void;
  audioLevel: number;
  getOutputLevel: () => number;
  textOnly: boolean;
}

const SILENCE_THRESHOLD = 0.01;
const SILENCE_DURATION_MS = 600;
const SAMPLE_RATE = 16000;
const INTERRUPT_THRESHOLD = 0.03;
const INTERRUPT_FRAMES = 3;
const ECHO_TAIL_MS = 500;
const PROMPT_STORAGE_KEY = "voiceChat.systemPrompt";
const BARGE_IN_STORAGE_KEY = "voiceChat.bargeIn";

function initialBargeIn(): boolean {
  if (new URLSearchParams(window.location.search).has("bargeIn")) return true;
  return localStorage.getItem(BARGE_IN_STORAGE_KEY) === "1";
}

// defaultPrompt (from /app-config) lets the prompt be viewed and edited before connecting;
// once connected the server's "prompt" message is authoritative.
export function useVoice(defaultPrompt?: string): UseVoiceReturn {
  const textOnly = new URLSearchParams(window.location.search).has("text");
  const [bargeIn, setBargeInState] = useState(initialBargeIn);
  const [prompt, setPromptInfo] = useState<PromptInfo | null>(null);

  useEffect(() => {
    if (defaultPrompt === undefined) return;
    setPromptInfo((prev) => {
      if (prev) return prev;
      const saved = localStorage.getItem(PROMPT_STORAGE_KEY);
      return { text: saved ?? defaultPrompt, default: defaultPrompt, overridden: saved !== null };
    });
  }, [defaultPrompt]);
  const [connectionState, setConnectionState] = useState<ConnectionState>("disconnected");
  const [listeningState, setListeningState] = useState<ListeningState>("idle");
  const [messages, setMessages] = useState<Message[]>([]);
  const [audioLevel, setAudioLevel] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const playbackContextRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const silenceTimerRef = useRef<number | null>(null);
  const audioBufferRef = useRef<Int16Array[]>([]);
  const isRecordingRef = useRef(false);
  const audioQueueRef = useRef<Promise<ArrayBuffer>[]>([]);
  const isPlayingRef = useRef(false);
  // Bumped on every stop so an in-flight playback loop knows it has been superseded.
  const playbackGenRef = useRef(0);
  const currentSourceRef = useRef<AudioBufferSourceNode | null>(null);
  // Taps assistant audio so the avatar can lip-sync to the actual output volume.
  const analyserRef = useRef<AnalyserNode | null>(null);
  const analyserDataRef = useRef<Float32Array<ArrayBuffer> | null>(null);
  const interruptCountRef = useRef(0);
  // Mic frames heard while the assistant is speaking; kept so barge-in doesn't clip the question.
  const bargeFramesRef = useRef<Int16Array[]>([]);
  const bargeInRef = useRef(bargeIn);
  const listenAfterRef = useRef(0);
  // A response is streaming from the server (between "transcript" and "response_end").
  const responseActiveRef = useRef(false);
  // Speech was sent and is being transcribed (between "audio_commit" and "transcript"/"no_speech").
  const awaitingTranscriptRef = useRef(false);
  // The user hit stop while their speech was still being transcribed; cancel that turn on arrival.
  const cancelNextTurnRef = useRef(false);
  // After a stop, ignore the cancelled response's remaining audio/text until the next turn starts.
  const dropResponseRef = useRef(false);

  const resetCapture = useCallback(() => {
    if (silenceTimerRef.current !== null) clearTimeout(silenceTimerRef.current);
    silenceTimerRef.current = null;
    audioBufferRef.current = [];
    interruptCountRef.current = 0;
  }, []);

  const playChime = useCallback((notes: { freq: number; start: number }[]) => {
    try {
      const ctx = new AudioContext();
      const now = ctx.currentTime;
      const master = ctx.createGain();
      master.gain.value = 0.18;
      master.connect(ctx.destination);
      notes.forEach(({ freq, start }) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = freq;
        const t = now + start;
        gain.gain.setValueAtTime(0, t);
        gain.gain.linearRampToValueAtTime(1, t + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, t + 0.28);
        osc.connect(gain);
        gain.connect(master);
        osc.start(t);
        osc.stop(t + 0.3);
      });
      setTimeout(() => ctx.close().catch(() => {}), 800);
    } catch {
      // Ignore audio errors — the chime is non-essential.
    }
  }, []);

  // Gentle ascending two-note chime (D5 -> A5) when we start listening.
  const playListeningChime = useCallback(() => {
    listenAfterRef.current = performance.now() + 410 + ECHO_TAIL_MS;
    playChime([
      { freq: 587.33, start: 0 },
      { freq: 880.0, start: 0.11 },
    ]);
  }, [playChime]);

  // Mirror of the listening chime, descending (A5 -> D5), when we stop listening.
  const playStopChime = useCallback(() => {
    playChime([
      { freq: 880.0, start: 0 },
      { freq: 587.33, start: 0.11 },
    ]);
  }, [playChime]);

  const stopPlayback = useCallback(() => {
    playbackGenRef.current++;
    audioQueueRef.current = [];
    isPlayingRef.current = false;
    interruptCountRef.current = 0;
    bargeFramesRef.current = [];
    const source = currentSourceRef.current;
    currentSourceRef.current = null;
    // onended still fires and resolves the superseded loop, which then exits on the generation check.
    source?.stop();
  }, []);

  // Stop the current response (playback + server generation). With fromVoice, the user is
  // already talking, so keep the frames that triggered barge-in as the start of the new question.
  const interrupt = useCallback((fromVoice = false) => {
    const bargeFrames = bargeFramesRef.current;
    const busy = isPlayingRef.current || responseActiveRef.current;
    stopPlayback();
    if (awaitingTranscriptRef.current && !responseActiveRef.current) {
      cancelNextTurnRef.current = true;
    }
    if (!busy) {
      if (cancelNextTurnRef.current) setListeningState("listening");
      return;
    }

    dropResponseRef.current = responseActiveRef.current;
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "assistant" && last.streaming) {
        return [...prev.slice(0, -1), { ...last, streaming: false, interrupted: true }];
      }
      return prev;
    });

    if (fromVoice) {
      audioBufferRef.current = bargeFrames;
    } else {
      resetCapture();
      listenAfterRef.current = performance.now() + ECHO_TAIL_MS;
    }
    setListeningState(textOnly ? "idle" : "listening");

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "interrupt" }));
    }
  }, [resetCapture, stopPlayback, textOnly]);

  const stop = useCallback(() => interrupt(false), [interrupt]);

  const setBargeIn = useCallback((enabled: boolean) => {
    bargeInRef.current = enabled;
    setBargeInState(enabled);
    localStorage.setItem(BARGE_IN_STORAGE_KEY, enabled ? "1" : "0");
  }, []);

  // text = null clears the override and restores the character/default prompt.
  const setPrompt = useCallback((text: string | null) => {
    const value = text?.trim() || null;
    if (value) localStorage.setItem(PROMPT_STORAGE_KEY, value);
    else localStorage.removeItem(PROMPT_STORAGE_KEY);

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "set_prompt", text: value }));
    } else {
      setPromptInfo((prev) =>
        prev && { ...prev, text: value ?? prev.default, overridden: value !== null },
      );
    }
  }, []);

  const playAudioQueue = useCallback(async () => {
    if (isPlayingRef.current || audioQueueRef.current.length === 0) return;
    resetCapture();
    isPlayingRef.current = true;
    const gen = playbackGenRef.current;
    setListeningState("speaking");

    const ctx = playbackContextRef.current;
    if (!ctx) return;
    if (ctx.state === "suspended") await ctx.resume();

    while (audioQueueRef.current.length > 0) {
      const pcmData = await audioQueueRef.current.shift()!;
      if (gen !== playbackGenRef.current) return;
      const int16 = new Int16Array(pcmData);
      const float32 = new Float32Array(int16.length);
      for (let i = 0; i < int16.length; i++) {
        float32[i] = int16[i] / 32768;
      }

      const buffer = ctx.createBuffer(1, float32.length, 24000);
      buffer.getChannelData(0).set(float32);

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      if (!analyserRef.current || analyserRef.current.context !== ctx) {
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        analyser.connect(ctx.destination);
        analyserRef.current = analyser;
      }
      source.connect(analyserRef.current);
      currentSourceRef.current = source;

      await new Promise<void>((resolve) => {
        source.onended = () => resolve();
        source.start();
      });

      if (gen !== playbackGenRef.current) return;
      currentSourceRef.current = null;
    }

    listenAfterRef.current = performance.now() + ECHO_TAIL_MS;
    isPlayingRef.current = false;
    setListeningState("listening");
  }, [resetCapture]);

  const sendAudioCommit = useCallback(() => {
    const frames = audioBufferRef.current;
    resetCapture();
    const ws = wsRef.current;
    // One 256 ms frame is often a click or residual speaker audio.
    if (frames.length < 2 || ws?.readyState !== WebSocket.OPEN) return;
    for (const frame of frames) ws.send(frame);
    ws.send(JSON.stringify({ type: "audio_commit" }));
    awaitingTranscriptRef.current = true;
    setError(null);
    setListeningState("processing");
  }, [resetCapture]);

  const connect = useCallback(async () => {
    setConnectionState("connecting");
    setError(null);

    try {
      const wsUrl = `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws`;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onerror = () => {
        setError("WebSocket connection failed — is the backend running?");
      };

      ws.addEventListener("open", () => {
        const savedPrompt = localStorage.getItem(PROMPT_STORAGE_KEY);
        if (savedPrompt) ws.send(JSON.stringify({ type: "set_prompt", text: savedPrompt }));
      });

      ws.onmessage = (event) => {
        if (event.data instanceof Blob) {
          if (dropResponseRef.current) return;
          audioQueueRef.current.push(event.data.arrayBuffer());
          playAudioQueue();
          return;
        }

        const data = JSON.parse(event.data);
        if (data.type === "transcript") {
          // A new turn has started; anything still playing belongs to the previous answer.
          stopPlayback();
          awaitingTranscriptRef.current = false;
          responseActiveRef.current = true;
          dropResponseRef.current = cancelNextTurnRef.current;
          if (cancelNextTurnRef.current) {
            cancelNextTurnRef.current = false;
            ws.send(JSON.stringify({ type: "interrupt" }));
          }
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            const base =
              last && last.role === "assistant" && last.streaming
                ? [...prev.slice(0, -1), { ...last, streaming: false, interrupted: true }]
                : prev;
            return [...base, { role: "user", text: data.text }];
          });
        } else if (data.type === "no_speech") {
          awaitingTranscriptRef.current = false;
          cancelNextTurnRef.current = false;
          if (!responseActiveRef.current && !isPlayingRef.current && !textOnly) {
            setListeningState("listening");
          }
        } else if (data.type === "response_chunk") {
          if (dropResponseRef.current) return;
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.streaming) {
              return [...prev.slice(0, -1), { ...last, text: last.text + data.text }];
            }
            return [...prev, { role: "assistant", text: data.text, streaming: true }];
          });
        } else if (data.type === "response_end") {
          responseActiveRef.current = false;
          if (dropResponseRef.current) {
            dropResponseRef.current = false;
            return;
          }
          if (!isPlayingRef.current && !textOnly) setListeningState("listening");
          if (!data.text) return;
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.streaming) {
              return [...prev.slice(0, -1), { role: "assistant", text: data.text }];
            }
            return [...prev, { role: "assistant", text: data.text }];
          });
        } else if (data.type === "prompt") {
          setPromptInfo({ text: data.text, default: data.default, overridden: data.overridden });
        } else if (data.type === "error") {
          setError(data.text);
        }
      };

      ws.onclose = () => {
        if (wsRef.current !== ws) return;
        resetCapture();
        setConnectionState("disconnected");
        setListeningState("idle");
        isRecordingRef.current = false;
      };

      if (textOnly) {
        ws.onopen = () => {
          setConnectionState("connected");
          setListeningState("idle");
          setError(null);

          const ctx = new AudioContext({ sampleRate: 24000 });
          audioContextRef.current = ctx;
          playbackContextRef.current = ctx;
        };
      } else {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
          setError("Microphone access requires HTTPS. Use https:// in the URL.");
          setConnectionState("disconnected");
          return;
        }

        // Register onopen before awaiting mic permission — the WebSocket can
        // connect while the browser permission prompt is open, and onopen fires
        // immediately on assignment if the socket is already OPEN.
        let micStream: MediaStream | null = null;
        ws.onopen = () => {
          if (micStream) {
            setConnectionState("connected");
            setListeningState("listening");
            setError(null);
            isRecordingRef.current = true;
            playListeningChime();
          }
        };

        // Calling getUserMedia directly triggers the browser permission prompt;
        // enumerateDevices() returns nothing before permission is granted.
        let stream: MediaStream;
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            audio: { channelCount: 1, echoCancellation: true },
          });
        } catch (err) {
          const name = err instanceof DOMException ? err.name : "";
          if (name === "NotFoundError" || name === "OverconstrainedError") {
            setError("No microphone found. Please connect a microphone and try again.");
          } else if (name === "NotAllowedError" || name === "SecurityError") {
            setError("Microphone access was blocked. Allow it in your browser's site settings (and macOS System Settings > Privacy & Security > Microphone), then retry.");
          } else {
            setError(`Could not access microphone: ${err instanceof Error ? err.message : String(err)}`);
          }
          ws.onerror = null;
          ws.onclose = null;
          ws.close();
          setConnectionState("disconnected");
          return;
        }
        micStream = stream;
        mediaStreamRef.current = stream;

        const ctx = new AudioContext({ sampleRate: SAMPLE_RATE });
        audioContextRef.current = ctx;

        const playbackCtx = new AudioContext({ sampleRate: 24000 });
        playbackContextRef.current = playbackCtx;

        const source = ctx.createMediaStreamSource(stream);
        const processor = ctx.createScriptProcessor(4096, 1, 1);
        processorRef.current = processor;

        // If the socket opened while we were waiting for mic permission, connect now.
        if (ws.readyState === WebSocket.OPEN) {
          setConnectionState("connected");
          setListeningState("listening");
          setError(null);
          isRecordingRef.current = true;
          playListeningChime();
        }

        processor.onaudioprocess = (e) => {
          if (!isRecordingRef.current || wsRef.current !== ws) return;
          if (performance.now() < listenAfterRef.current) return;

          const input = e.inputBuffer.getChannelData(0);
          let sum = 0;
          for (let i = 0; i < input.length; i++) {
            sum += input[i] * input[i];
          }
          const rms = Math.sqrt(sum / input.length);
          setAudioLevel(rms);

          if (isPlayingRef.current) {
            if (!bargeInRef.current) return;
            if (rms > INTERRUPT_THRESHOLD) {
              const frame = new Int16Array(input.length);
              for (let i = 0; i < input.length; i++) {
                frame[i] = Math.max(-32768, Math.min(32767, input[i] * 32768));
              }
              bargeFramesRef.current.push(frame);
              interruptCountRef.current++;
              if (interruptCountRef.current >= INTERRUPT_FRAMES) {
                interrupt(true);
              }
            } else {
              interruptCountRef.current = 0;
              bargeFramesRef.current = [];
            }
            return;
          }

          const int16 = new Int16Array(input.length);
          for (let i = 0; i < input.length; i++) {
            int16[i] = Math.max(-32768, Math.min(32767, input[i] * 32768));
          }

          if (rms > SILENCE_THRESHOLD) {
            audioBufferRef.current.push(int16);
            if (silenceTimerRef.current) {
              clearTimeout(silenceTimerRef.current);
              silenceTimerRef.current = null;
            }
          } else {
            if (audioBufferRef.current.length > 0 && !silenceTimerRef.current) {
              silenceTimerRef.current = window.setTimeout(() => {
                sendAudioCommit();
                silenceTimerRef.current = null;
              }, SILENCE_DURATION_MS);
            }
          }
        };

        source.connect(processor);
        processor.connect(ctx.destination);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(`Connection failed: ${msg}`);
      setConnectionState("disconnected");
    }
  }, [sendAudioCommit, playAudioQueue, textOnly, interrupt, playListeningChime, resetCapture, stopPlayback]);

  const disconnect = useCallback(() => {
    resetCapture();
    stopPlayback();
    responseActiveRef.current = false;
    awaitingTranscriptRef.current = false;
    cancelNextTurnRef.current = false;
    dropResponseRef.current = false;
    playStopChime();
    isRecordingRef.current = false;
    wsRef.current?.close();
    processorRef.current?.disconnect();
    mediaStreamRef.current?.getTracks().forEach((t) => t.stop());
    audioContextRef.current?.close();
    if (playbackContextRef.current && playbackContextRef.current !== audioContextRef.current) {
      playbackContextRef.current.close();
    }
    setConnectionState("disconnected");
    setListeningState("idle");
  }, [playStopChime, resetCapture, stopPlayback]);

  useEffect(() => {
    return () => {
      disconnect();
    };
  }, [disconnect]);

  const sendJson = useCallback((data: unknown) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(data));
    }
  }, []);

  const sendText = useCallback((text: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      // The server cancels any in-progress response when new input arrives.
      stopPlayback();
      dropResponseRef.current = responseActiveRef.current;
      setError(null);
      wsRef.current.send(JSON.stringify({ type: "text_input", text }));
    }
  }, [stopPlayback]);

  // RMS of the audio currently playing (0 when silent). Cheap enough to call every frame.
  const getOutputLevel = useCallback(() => {
    const analyser = analyserRef.current;
    if (!analyser || !currentSourceRef.current) return 0;
    let data = analyserDataRef.current;
    if (!data || data.length !== analyser.fftSize) {
      data = new Float32Array(analyser.fftSize);
      analyserDataRef.current = data;
    }
    analyser.getFloatTimeDomainData(data);
    let sum = 0;
    for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
    return Math.sqrt(sum / data.length);
  }, []);

  return {
    connectionState, listeningState, messages, error, connect, disconnect, sendJson, sendText,
    stop, prompt, setPrompt, bargeIn, setBargeIn, audioLevel, getOutputLevel, textOnly,
  };
}
