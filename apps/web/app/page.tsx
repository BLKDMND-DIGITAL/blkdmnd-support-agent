import { AgentProvider } from "@/components/AgentProvider";
import Chat from "@/components/Chat";
import Header from "@/components/Header";
import ObservabilityDrawer from "@/components/ObservabilityDrawer";
import VoicePanel from "@/components/VoicePanel";

export default function Page() {
  return (
    <AgentProvider>
      <main>
        <Header />
        <div className="grid">
          <div className="col">
            <Chat />
            <VoicePanel />
          </div>
          <ObservabilityDrawer />
        </div>
      </main>
    </AgentProvider>
  );
}
