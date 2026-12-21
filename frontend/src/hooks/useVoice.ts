import { useCallback, useEffect, useRef, useState } from "react";

export type ConnectionState = "disconnected" | "connecting" | "connected";
export type ListeningState = "idle" | "listening" | "processing" | "speaking";

interface Message {
  role: "user" | "assistant";
  text: string;
  streaming?: boolean;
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
  audioLevel: number;
  textOnly: boolean;
}

const SILENCE_THRESHOLD = 0.01;
const SILENCE_DURATION_MS = 600;
const SAMPLE_RATE = 16000;
const INTERRUPT_THRESHOLD = 0.03;
const INTERRUPT_FRAMES = 3;
const ECHO_TAIL_MS = 500;

export function useVoice(): UseVoiceReturn {
  const textOnly = new URLSearchParams(window.location.search).has("text");
  const allowBargeIn = new URLSearchParams(window.location.search).has("bargeIn");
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
  const currentSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const interruptCountRef = useRef(0);
  const listenAfterRef = useRef(0);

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

  const interrupt = useCallback(() => {
    if (currentSourceRef.current) {
      currentSourceRef.current.onended = null;
      currentSourceRef.current.stop();
      currentSourceRef.current = null;
    }
    audioQueueRef.current = [];
    isPlayingRef.current = false;
    interruptCountRef.current = 0;
    setListeningState("listening");

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "interrupt" }));
    }
  }, []);

  const playAudioQueue = useCallback(async () => {
    if (isPlayingRef.current || audioQueueRef.current.length === 0) return;
    resetCapture();
    isPlayingRef.current = true;
    setListeningState("speaking");

    const ctx = playbackContextRef.current;
    if (!ctx) return;
    if (ctx.state === "suspended") await ctx.resume();

    while (audioQueueRef.current.length > 0) {
      const pcmData = await audioQueueRef.current.shift()!;
      const int16 = new Int16Array(pcmData);
      const float32 = new Float32Array(int16.length);
      for (let i = 0; i < int16.length; i++) {
        float32[i] = int16[i] / 32768;
      }

      const buffer = ctx.createBuffer(1, float32.length, 24000);
      buffer.getChannelData(0).set(float32);

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);
      currentSourceRef.current = source;

      await new Promise<void>((resolve) => {
        source.onended = () => resolve();
        source.start();
      });

      currentSourceRef.current = null;

      if (!isPlayingRef.current) return;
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

      ws.onmessage = (event) => {
        if (event.data instanceof Blob) {
          audioQueueRef.current.push(event.data.arrayBuffer());
          playAudioQueue();
          return;
        }

        const data = JSON.parse(event.data);
        if (data.type === "transcript") {
          setMessages((prev) => [...prev, { role: "user", text: data.text }]);
        } else if (data.type === "response_chunk") {
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.streaming) {
              return [...prev.slice(0, -1), { ...last, text: last.text + data.text }];
            }
            return [...prev, { role: "assistant", text: data.text, streaming: true }];
          });
        } else if (data.type === "response_end") {
          if (!isPlayingRef.current && !textOnly) setListeningState("listening");
          if (!data.text) return;
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.streaming) {
              return [...prev.slice(0, -1), { role: "assistant", text: data.text }];
            }
            return [...prev, { role: "assistant", text: data.text }];
          });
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
            if (!allowBargeIn) return;
            if (rms > INTERRUPT_THRESHOLD) {
              interruptCountRef.current++;
              if (interruptCountRef.current >= INTERRUPT_FRAMES) {
                interrupt();
              }
            } else {
              interruptCountRef.current = 0;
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
  }, [sendAudioCommit, playAudioQueue, textOnly, interrupt, playListeningChime, resetCapture, allowBargeIn]);

  const disconnect = useCallback(() => {
    resetCapture();
    audioQueueRef.current = [];
    isPlayingRef.current = false;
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
  }, [playStopChime, resetCapture]);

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
      if (isPlayingRef.current) {
        if (currentSourceRef.current) {
          currentSourceRef.current.onended = null;
          currentSourceRef.current.stop();
          currentSourceRef.current = null;
        }
        audioQueueRef.current = [];
        isPlayingRef.current = false;
      }
      setError(null);
      wsRef.current.send(JSON.stringify({ type: "text_input", text }));
    }
  }, []);

  return { connectionState, listeningState, messages, error, connect, disconnect, sendJson, sendText, audioLevel, textOnly };
}
