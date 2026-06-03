import { ListeningState } from "../hooks/useVoice";

interface VoiceOrbProps {
  state: ListeningState;
  audioLevel: number;
  onClick: () => void;
}

export function VoiceOrb({ state, audioLevel, onClick }: VoiceOrbProps) {
  const scale = 1 + audioLevel * 3;
  const stateColors: Record<ListeningState, string> = {
    idle: "#333",
    listening: "#4f46e5",
    processing: "#f59e0b",
    speaking: "#10b981",
  };

  const color = stateColors[state];
  const pulseClass = state === "listening" ? "pulse" : "";

  return (
    <div className="orb-container" onClick={onClick}>
      <div
        className={`orb ${pulseClass}`}
        style={{
          transform: `scale(${scale})`,
          background: `radial-gradient(circle at 30% 30%, ${color}, ${color}88)`,
          boxShadow: `0 0 ${40 + audioLevel * 100}px ${color}66`,
        }}
      />
      <span className="orb-label">
        {state === "idle" && "Click to start"}
        {state === "listening" && "Listening..."}
        {state === "processing" && "Thinking..."}
        {state === "speaking" && "Speaking..."}
      </span>
    </div>
  );
}
