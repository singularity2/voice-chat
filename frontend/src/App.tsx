import { useVoice } from "./hooks/useVoice";
import { VoiceOrb } from "./components/VoiceOrb";
import { MessageList } from "./components/MessageList";
import "./App.css";

export default function App() {
  const { connectionState, listeningState, messages, error, connect, disconnect, audioLevel } =
    useVoice();

  const handleOrbClick = () => {
    if (connectionState === "disconnected") {
      connect();
    } else {
      disconnect();
    }
  };

  return (
    <div className="app">
      <header className="header">
        <h1>Voice Assistant</h1>
        <span className={`status status-${connectionState}`}>{connectionState}</span>
      </header>
      <main className="main">
        <MessageList messages={messages} />
        {error && <div className="error">{error}</div>}
        <VoiceOrb state={listeningState} audioLevel={audioLevel} onClick={handleOrbClick} />
      </main>
    </div>
  );
}
