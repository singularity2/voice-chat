import { useVoice } from "./hooks/useVoice";
import { VoiceOrb } from "./components/VoiceOrb";
import { MessageList } from "./components/MessageList";
import { CharacterSelect } from "./components/CharacterSelect";
import "./App.css";

export default function App() {
  const { connectionState, listeningState, messages, error, connect, disconnect, sendJson, audioLevel } =
    useVoice();

  const handleOrbClick = () => {
    if (connectionState === "disconnected") {
      connect();
    } else {
      disconnect();
    }
  };

  const handleCharacterChange = (id: string) => {
    sendJson({ type: "set_character", character: id });
  };

  return (
    <div className="app">
      <header className="header">
        <h1>Voice Assistant</h1>
        <div className="header-controls">
          <CharacterSelect onSelect={handleCharacterChange} />
          <span className={`status status-${connectionState}`}>{connectionState}</span>
        </div>
      </header>
      <main className="main">
        <MessageList messages={messages} />
        {error && <div className="error">{error}</div>}
        <VoiceOrb state={listeningState} audioLevel={audioLevel} onClick={handleOrbClick} />
      </main>
    </div>
  );
}
