import { ListeningState } from "../hooks/useVoice";
import { RobotFace } from "./RobotFace";

interface VoiceOrbProps {
  state: ListeningState;
  connecting: boolean;
  audioLevel: number;
  getOutputLevel: () => number;
  onClick: () => void;
}

const LABELS: Record<ListeningState, string> = {
  idle: "Tap to talk",
  listening: "Listening... (tap to end)",
  processing: "Thinking... (tap or Esc to stop)",
  speaking: "Speaking... (tap or Esc to stop)",
};

export function VoiceOrb({ state, connecting, audioLevel, getOutputLevel, onClick }: VoiceOrbProps) {
  const label = connecting ? "Connecting..." : LABELS[state];
  // Lean in slightly with the user's voice while listening.
  const scale = state === "listening" ? 1 + Math.min(audioLevel * 2, 0.12) : 1;

  return (
    <button
      type="button"
      className={`orb-container ${state === "idle" ? "orb-idle" : ""}`}
      onClick={onClick}
      disabled={connecting}
      aria-label={label}
    >
      <span className="robot-wrap" style={{ transform: `scale(${scale})` }}>
        <RobotFace state={state} asleep={state === "idle"} getOutputLevel={getOutputLevel} />
      </span>
      <span className="orb-label">{label}</span>
    </button>
  );
}
