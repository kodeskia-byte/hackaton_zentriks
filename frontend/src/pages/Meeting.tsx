import {
  MoreHorizontal,
  Pause,
  BarChart3,
  Captions,
  FileDown,
  Hand,
  LayoutGrid,
  Loader2,
  Maximize2,
  MessageSquare,
  Mic,
  MicOff,
  Minimize2,
  MonitorUp,
  PhoneOff,
  Play,
  Send,
  SmilePlus,
  Square,
  UserSquare2,
  Users,
  Video,
  VideoOff,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api, storedApiKey } from "../api/client";
import { intent, isUserSpeech, pick } from "../lib/turnTaking";
import { SharedScreen, type ScreenOverview, type Visual } from "./MeetingScreen";

type MeetingAgent = {
  id: string;
  name: string;
  role: string;
  color: string;
  photo: string;
  headline: string;
  findings: string[];
  status: "ok" | "warn" | "idle";
  speech: string;
  visual?: Visual;
};

type Recommendation = { priority: "alta" | "media" | "baja"; agent: string; text: string };

type Briefing = {
  generated_at: string;
  overview: string;
  summary: { runs_total: number; load_runs: number; flow_runs: number; mean_success: number | null; gate: Record<string, number> };
  agents: MeetingAgent[];
  recommendations: Recommendation[];
  runs: { id: string; name: string; status: string; success: number | null; gate: string | null; mode: string }[];
  method: string;
};

type Reply = {
  agent_id: string;
  agent: string;
  text: string;
  recommendations: Recommendation[];
  followups: string[];
  chime: { agent_id: string; agent: string; text: string } | null;
};
type Line = { id: number; speaker: string; agentId?: string; text: string };
// Lo que dice la sala se arma como una charla de varios turnos con un cursor (turno y fragmento),
// así una interrupción se puede retomar desde la frase que quedó cortada.
type Segment = { agentId: string; who: string; text: string; screen?: string };
type Talk = { kind: "presentation" | "answer" | "aside"; segments: Segment[]; seg: number; part: number; logged: number; prefix?: string; followups?: string[] };
const PART = 220; // fragmentos cortos: al retomar se repite poco
type Reaction = { id: number; emoji: string; left: number };
type Layout = "speaker" | "grid";

// Voz del navegador: tono y velocidad distintos por agente (y una voz distinta si hay varias en español).
const VOICE: Record<string, { pitch: number; rate: number }> = {
  stress: { pitch: 1.0, rate: 1.08 },
  chaos: { pitch: 0.75, rate: 1.0 },
  blackbox: { pitch: 1.15, rate: 0.98 },
  gate: { pitch: 0.9, rate: 0.95 },
  compare: { pitch: 1.3, rate: 1.04 },
};
const REACTIONS = ["👍", "👏", "🎉", "❤️", "🤔", "😮"];
const STARTERS = ["¿Cómo resistió el agente las fallas?", "¿Por qué falló el gate?", "¿Cuál fue la latencia?", "¿Qué recomiendan?"];

type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
};

function recognitionCtor(): (new () => Recognition) | null {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

function pct(value: number | null) {
  return value === null || value === undefined ? "N/A" : `${Math.round(value * 100)} %`;
}

function sentences(text: string): string[] {
  // Chrome corta utterances largas (~15 s): se lee por oración.
  // Corta solo si después del punto hay un espacio: "2.0 s" o "p95" no se parten.
  const parts = text.split(/(?<=[.!?…])\s+/).map((part) => part.trim()).filter(Boolean);
  return parts.length ? parts : [text];
}

function chunks(text: string, max = 550): string[] {
  const out: string[] = [];
  let current = "";
  for (const sentence of sentences(text)) {
    if ((current + " " + sentence).trim().length > max && current) {
      out.push(current.trim());
      current = sentence;
    } else current = `${current} ${sentence}`;
  }
  if (current.trim()) out.push(current.trim().slice(0, 600));
  return out;
}

function clock(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function authHeaders() {
  const headers = new Headers({ "Content-Type": "application/json" });
  const key = storedApiKey();
  if (key) headers.set("X-API-Key", key);
  return headers;
}

export function MeetingPage() {
  const navigate = useNavigate();
  const [briefing, setBriefing] = useState<Briefing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [limit, setLimit] = useState(30);
  const [layout, setLayout] = useState<Layout>("speaker");
  const [speaking, setSpeaking] = useState<string | null>(null);
  const [focus, setFocus] = useState<string>("gate"); // agente en el escenario principal
  const [screen, setScreen] = useState<string | null>("overview"); // qué se "comparte": overview, un agente o nada
  const [level, setLevel] = useState(0); // intensidad del anillo del orador (0..1)
  const [caption, setCaption] = useState<{ who: string; text: string } | null>(null);
  const [captionsOn, setCaptionsOn] = useState(true);
  const [presenting, setPresenting] = useState(false);
  const [micOn, setMicOn] = useState(false);
  const [hearing, setHearing] = useState("");
  const [camOn, setCamOn] = useState(false);
  const [hand, setHand] = useState(false);
  const [reactions, setReactions] = useState<Reaction[]>([]);
  const [reactOpen, setReactOpen] = useState(false);
  const [panel, setPanel] = useState<"chat" | "analysis" | null>(() => (window.matchMedia("(min-width: 1024px)").matches ? "chat" : null));
  const [moreOpen, setMoreOpen] = useState(false);
  const [transcript, setTranscript] = useState<Line[]>([]);
  const [followups, setFollowups] = useState<string[]>(STARTERS);
  const [draft, setDraft] = useState("");
  const [asking, setAsking] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [provider, setProvider] = useState<"browser" | "elevenlabs">("browser");
  // Por qué no suena ElevenLabs (falta la key o la API respondió con error). null = todo bien.
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [fullscreen, setFullscreen] = useState(false);
  const roomRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recognitionRef = useRef<Recognition | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const micWanted = useRef(false);
  const handRef = useRef(false);
  const speakToken = useRef(0);
  const talkRef = useRef<Talk | null>(null); // lo que se está diciendo ahora
  const pausedRef = useRef<Talk | null>(null); // lo que quedó interrumpido y se puede retomar
  const backlogRef = useRef<Talk | null>(null); // la presentación, en espera mientras se responde una pregunta
  const askedResume = useRef(false); // el agente preguntó "¿sigo?": un "sí" alcanza
  const echoRef = useRef({ text: "", until: 0 }); // lo último que dijo un agente, para no tomarlo como la persona
  const ttsCache = useRef(new Map<string, Promise<Blob | null>>());
  const tipShown = useRef(false);
  // Otra pestaña con la sala abierta: cuando una habla, las demás hacen pausa (nunca dos voces encima).
  const roomChannel = useRef<BroadcastChannel | null>(null);
  const roomId = useRef(Math.random().toString(36).slice(2));
  const [paused, setPaused] = useState<string | null>(null); // quién hizo una pausa para escuchar
  const lineId = useRef(0);
  const chatEnd = useRef<HTMLDivElement>(null);
  const askRef = useRef<(question: string) => Promise<void>>(async () => undefined);
  const interruptRef = useRef<() => void>(() => undefined);
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
  const canListen = recognitionCtor() !== null;

  const load = useCallback(async () => {
    setError(null);
    try {
      setBriefing(await api<Briefing>(`/api/v1/meeting/briefing?limit=${limit}`));
    } catch (reason) {
      setError(meetingError(reason, "No se pudo cargar el análisis"));
    }
  }, [limit]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    api<{ provider: "browser" | "elevenlabs"; reason: string | null; last_error: string | null }>("/api/v1/meeting/voice")
      .then((data) => {
        setProvider(data.provider);
        setVoiceNotice(data.reason ?? data.last_error);
      })
      .catch(() => setProvider("browser"));
    const timer = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    const onFull = () => setFullscreen(document.fullscreenElement === roomRef.current);
    document.addEventListener("fullscreenchange", onFull);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("fullscreenchange", onFull);
    };
  }, []);

  useEffect(() => {
    if (!canSpeak) return;
    const pick = () => setVoices(window.speechSynthesis.getVoices().filter((voice) => voice.lang.toLowerCase().startsWith("es")));
    pick();
    window.speechSynthesis.addEventListener("voiceschanged", pick);
    return () => {
      window.speechSynthesis.removeEventListener("voiceschanged", pick);
      window.speechSynthesis.cancel();
    };
  }, [canSpeak]);

  useEffect(() => {
    // Con llaves: en Chromium reciente scrollIntoView devuelve una Promise y useEffect la tomaría como cleanup.
    chatEnd.current?.scrollIntoView({ block: "end" });
  }, [transcript.length, followups]);

  // Al salir de la sala se apagan cámara, micrófono y voz.
  useEffect(
    () => () => {
      streamRef.current?.getTracks().forEach((track) => track.stop());
      micWanted.current = false;
      recognitionRef.current?.abort();
      audioRef.current?.pause();
    },
    [],
  );

  // El anillo del orador decae solo; cada palabra lo vuelve a encender.
  useEffect(() => {
    if (level <= 0.25) return;
    const timer = window.setTimeout(() => setLevel((value) => Math.max(0.25, value - 0.35)), 140);
    return () => window.clearTimeout(timer);
  }, [level]);

  const agents = briefing?.agents ?? [];
  const byId = useMemo(() => Object.fromEntries(agents.map((agent) => [agent.id, agent])), [agents]);
  const agentIndex = useMemo(() => Object.fromEntries(agents.map((agent, index) => [agent.id, index])), [agents]);
  const overview: ScreenOverview | null = briefing
    ? { overview: briefing.overview, runs_total: briefing.summary.runs_total, mean_success: briefing.summary.mean_success, gate: briefing.summary.gate, agents }
    : null;

  const add = (line: Omit<Line, "id">) => setTranscript((current) => [...current, { ...line, id: ++lineId.current }]);

  // Corta la voz sin olvidar lo pendiente (eso lo decide quien llama).
  function silence() {
    speakToken.current += 1;
    if (canSpeak) window.speechSynthesis.cancel();
    audioRef.current?.pause();
    talkRef.current = null;
    echoRef.current.until = Date.now() + 2500;
    setSpeaking(null);
    setCaption(null);
    setLevel(0);
  }

  // Detener del todo: no queda nada para retomar.
  function stopSpeaking() {
    silence();
    pausedRef.current = null;
    backlogRef.current = null;
    askedResume.current = false;
    setPaused(null);
    setPresenting(false);
  }

  // ---------------------------------------------------------------- voz

  function speakBrowser(agentId: string | null, text: string, token: number): Promise<void> {
    if (!canSpeak) {
      // Sin síntesis de voz: el subtítulo queda unos segundos según el largo.
      return new Promise((resolve) => window.setTimeout(resolve, Math.min(9000, 1200 + text.length * 35)));
    }
    const params = VOICE[agentId ?? ""] ?? { pitch: 1, rate: 1 };
    const voice = voices.length ? voices[(agentIndex[agentId ?? ""] ?? 0) % voices.length] : undefined;
    return new Promise((resolve) => {
      const parts = sentences(text);
      let index = 0;
      const next = () => {
        if (token !== speakToken.current || index >= parts.length) return resolve();
        const utterance = new SpeechSynthesisUtterance(parts[index]);
        utterance.lang = voice?.lang || "es-ES";
        if (voice) utterance.voice = voice;
        utterance.pitch = params.pitch;
        utterance.rate = params.rate;
        utterance.onboundary = () => setLevel(1);
        // Si el motor no avisa el final (sin salida de audio, pestaña oculta), se avanza igual.
        let done = false;
        const advance = () => {
          if (done) return;
          done = true;
          window.clearTimeout(guard);
          index += 1;
          next();
        };
        const guard = window.setTimeout(() => {
          window.speechSynthesis.cancel();
          advance();
        }, 2500 + parts[index].length * 110);
        utterance.onend = advance;
        utterance.onerror = advance;
        window.speechSynthesis.speak(utterance);
        setLevel(1);
      };
      next();
    });
  }

  function fetchTts(agentId: string, text: string): Promise<Blob | null> {
    const key = `${agentId}|${text}`;
    const cached = ttsCache.current.get(key);
    if (cached) return cached;
    const pending = fetch("/api/v1/meeting/tts", { method: "POST", headers: authHeaders(), body: JSON.stringify({ agent_id: agentId, text }) })
      .then(async (response) => {
        if (!response.ok) {
          const detail = await response.json().then((body: { detail?: string }) => body.detail).catch(() => undefined);
          setVoiceNotice(detail ?? `ElevenLabs HTTP ${response.status}`);
          ttsCache.current.delete(key);
          return null;
        }
        setVoiceNotice(null);
        return response.blob();
      })
      .catch(() => {
        ttsCache.current.delete(key);
        return null;
      });
    ttsCache.current.set(key, pending);
    if (ttsCache.current.size > 40) ttsCache.current.delete(ttsCache.current.keys().next().value as string);
    return pending;
  }

  async function speakEleven(agentId: string, text: string, token: number, next?: Segment): Promise<boolean> {
    // Voz real (ElevenLabs) con medidor de nivel sobre el audio. false = no se pudo, usar el navegador.
    const blob = await fetchTts(agentId, text);
    if (!blob) return false;
    // Lo interrumpieron (mano, voz, Esc) mientras se descargaba: no reproducir.
    if (token !== speakToken.current) return true;
    // El fragmento siguiente se pide mientras suena este: sin silencios entre frases.
    if (next) void fetchTts(next.agentId, next.text);
    // Una sola voz a la vez: si quedó sonando un audio anterior, se corta antes del nuevo.
    audioRef.current?.pause();
    if (canSpeak) window.speechSynthesis.cancel();
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    audioRef.current = audio;
    let meter = 0;
    let ctx: AudioContext | null = null;
    try {
      ctx = new AudioContext();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      ctx.createMediaElementSource(audio).connect(analyser);
      analyser.connect(ctx.destination);
      const buf = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteFrequencyData(buf);
        setLevel(Math.min(1, buf.reduce((a, b) => a + b, 0) / buf.length / 90));
        meter = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      /* sin Web Audio: el anillo queda fijo */
    }
    await new Promise<void>((resolve) => {
      audio.onended = () => resolve();
      audio.onerror = () => resolve();
      audio.onpause = () => resolve();
      audio.play().catch(() => resolve());
    });
    cancelAnimationFrame(meter);
    // Cerrar siempre: si se interrumpe no hay "ended" y Chrome limita los AudioContext abiertos.
    void ctx?.close().catch(() => undefined);
    URL.revokeObjectURL(url);
    return true;
  }

  async function speakPart(agentId: string, text: string, token: number, next?: Segment) {
    if (provider === "elevenlabs") {
      const ok = await speakEleven(agentId, text, token, next).catch(() => false);
      if (ok) return;
    }
    await speakBrowser(agentId, text, token);
  }

  function finish(token: number) {
    if (token !== speakToken.current) return;
    setSpeaking(null);
    setCaption(null);
    setLevel(0);
  }

  // Dice una charla desde su cursor. false = la interrumpieron (el cursor queda en la frase cortada).
  async function runTalk(talk: Talk, token: number): Promise<boolean> {
    talkRef.current = talk;
    while (talk.seg < talk.segments.length) {
      const segment = talk.segments[talk.seg];
      if (talk.logged <= talk.seg) {
        add({ speaker: segment.who, agentId: segment.agentId, text: segment.text });
        talk.logged = talk.seg + 1;
      }
      if (segment.screen) setScreen(segment.screen);
      setSpeaking(segment.agentId);
      setFocus(segment.agentId);
      const parts = chunks(segment.text, PART);
      while (talk.part < parts.length) {
        if (token !== speakToken.current) return false;
        const text = talk.prefix ? `${talk.prefix} ${parts[talk.part]}` : parts[talk.part];
        talk.prefix = undefined;
        setCaption({ who: segment.who, text });
        roomChannel.current?.postMessage({ speaking: roomId.current });
        echoRef.current ={ text: `${echoRef.current.text.slice(-300)} ${text}`, until: Infinity };
        const following = talk.segments[talk.seg + 1];
        const next: Segment | undefined =
          talk.part + 1 < parts.length
            ? { agentId: segment.agentId, who: segment.who, text: parts[talk.part + 1] }
            : following
              ? { ...following, text: chunks(following.text, PART)[0] }
              : undefined;
        await speakPart(segment.agentId, text, token, next);
        if (token !== speakToken.current) return false;
        talk.part += 1;
      }
      talk.seg += 1;
      talk.part = 0;
    }
    if (token !== speakToken.current) return false;
    talkRef.current = null;
    echoRef.current.until = Date.now() + 2500;
    finish(token);
    return true;
  }

  // Frases cortas de cortesía ("Sí, dime"): no van a la transcripción ni se retoman.
  async function aside(agentId: string, who: string, text: string) {
    const token = ++speakToken.current;
    await runTalk({ kind: "aside", segments: [{ agentId, who, text }], seg: 0, part: 0, logged: 1 }, token);
  }

  // El agente se calla para escuchar, como haría una persona. Lo que estaba diciendo queda en pausa.
  function interrupt() {
    const talk = talkRef.current;
    if (!talk) return null;
    const segment = talk.segments[talk.seg];
    silence();
    if (talk.kind !== "aside") {
      pausedRef.current = talk;
      askedResume.current = false;
      setPaused(segment?.who ?? "El agente");
      if (talk.kind === "presentation") setPresenting(false);
    }
    return segment ?? null;
  }

  async function resume() {
    const talk = pausedRef.current ?? backlogRef.current;
    if (!talk) return;
    if (talk === backlogRef.current) backlogRef.current = null;
    pausedRef.current = null;
    askedResume.current = false;
    setPaused(null);
    lowerHand();
    silence();
    const token = ++speakToken.current;
    talk.prefix = pick(["Bien, como decía.", "Sigo entonces.", "Perfecto, retomo.", "Bueno, continúo."]);
    if (talk.kind === "presentation") setPresenting(true);
    if (await runTalk(talk, token)) await afterTalk(talk, token);
  }

  async function afterTalk(talk: Talk, token: number) {
    if (token !== speakToken.current) return;
    if (talk.kind === "presentation") setPresenting(false);
    if (talk.kind !== "answer") return;
    setFollowups(talk.followups ?? []);
    if (backlogRef.current) {
      // Respondida la pregunta, se ofrece volver a la presentación y se espera la respuesta.
      pausedRef.current = backlogRef.current;
      backlogRef.current = null;
      setPaused("Z-Gate");
      await aside("gate", "Z-Gate", pick(["¿Sigo con la presentación?", "¿Les parece si continúo con la presentación?", "¿Retomo donde quedamos?"]));
      askedResume.current = true;
    }
  }

  // ---------------------------------------------------------------- presentación y preguntas

  async function present() {
    if (!briefing) return;
    stopSpeaking();
    setPresenting(true);
    setLayout("speaker");
    if (canListen && !micWanted.current && !tipShown.current) {
      tipShown.current = true;
      add({ speaker: "Sistema", text: "Activá el micrófono (Ctrl+D) para interrumpir hablando, como en una reunión. También podés levantar la mano. Para que sigan, decí «continuá»." });
    }
    const token = ++speakToken.current;
    const segments: Segment[] = [
      { agentId: "gate", who: "Z-Gate", text: `Bienvenidos a la sala de agentes Z. ${briefing.overview}`, screen: "overview" },
      ...briefing.agents.map((agent) => ({ agentId: agent.id, who: agent.name, text: agent.speech, screen: agent.id })),
    ];
    const recs = briefing.recommendations.slice(0, 3);
    if (recs.length) segments.push({ agentId: "gate", who: "Z-Gate", text: "Nuestras recomendaciones principales: " + recs.map((r, i) => `${i + 1}. ${r.text}`).join(" "), screen: "overview" });
    segments.push({ agentId: "gate", who: "Z-Gate", text: "Eso es todo. Pueden preguntarnos por micrófono o por el chat, y descargar el informe en PDF.", screen: "overview" });
    const talk: Talk = { kind: "presentation", segments, seg: 0, part: 0, logged: 0 };
    if (await runTalk(talk, token)) await afterTalk(talk, token);
  }

  async function ask(question: string) {
    const text = question.trim();
    if (!text || asking) return;
    if (talkRef.current) interrupt(); // escribió o habló mientras un agente hablaba
    add({ speaker: "Tú", text });
    lowerHand();
    const pending = pausedRef.current ?? backlogRef.current;
    const meaning = intent(text, askedResume.current);
    if (pending && meaning === "resume") {
      void resume();
      return;
    }
    if (pending && meaning === "decline") {
      pausedRef.current = null;
      backlogRef.current = null;
      askedResume.current = false;
      setPaused(null);
      void aside("gate", "Z-Gate", pick(["Perfecto. Quedamos atentos a sus preguntas.", "De acuerdo, lo dejamos ahí."]));
      return;
    }
    if (meaning === "hold") {
      // "Esperá", "un momento": el agente queda callado escuchando.
      void aside(byId[focus] ? focus : "gate", byId[focus]?.name ?? "Z-Gate", pick(["Sí, dime.", "Claro, te escucho.", "Sí, adelante."]));
      return;
    }
    // Una pregunta nueva: la presentación queda en espera; una respuesta a medias se descarta.
    if (pausedRef.current?.kind === "presentation") backlogRef.current = pausedRef.current;
    pausedRef.current = null;
    askedResume.current = false;
    setPaused(null);
    silence();
    setAsking(true);
    setFollowups([]);
    try {
      const reply = await api<Reply>("/api/v1/meeting/ask", { method: "POST", body: JSON.stringify({ question: text, limit }) });
      setAsking(false);
      const token = ++speakToken.current;
      const segments: Segment[] = [{ agentId: reply.agent_id, who: reply.agent, text: reply.text, screen: reply.agent_id }];
      // Otro agente agrega su mirada: una conversación, no un monólogo.
      if (reply.chime) segments.push({ agentId: reply.chime.agent_id, who: reply.chime.agent, text: reply.chime.text, screen: reply.chime.agent_id });
      const talk: Talk = { kind: "answer", segments, seg: 0, part: 0, logged: 0, followups: reply.followups ?? [] };
      if (await runTalk(talk, token)) await afterTalk(talk, token);
    } catch (reason) {
      setAsking(false);
      setFollowups(STARTERS);
      add({ speaker: "Sistema", text: meetingError(reason, "No se pudo responder") });
    }
  }
  askRef.current = ask;
  interruptRef.current = () => void interrupt();

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel("zentral-meeting-voice");
    channel.onmessage = (event: MessageEvent<{ speaking?: string }>) => {
      if (event.data?.speaking && event.data.speaking !== roomId.current && talkRef.current) interruptRef.current();
    };
    roomChannel.current = channel;
    return () => {
      channel.close();
      roomChannel.current = null;
    };
  }, []);

  // ---------------------------------------------------------------- micrófono, cámara, mano, reacciones

  function startRecognition() {
    const Ctor = recognitionCtor();
    if (!Ctor) return;
    const recognition = new Ctor();
    recognition.lang = "es-ES";
    recognition.continuous = true;
    recognition.interimResults = true;
    // El micrófono queda abierto mientras hablan los agentes: si la persona habla encima, el agente se calla.
    // Lo que se parece a lo que el agente acaba de decir es su propio eco por el parlante y se ignora.
    const isEcho = (heard: string) => {
      const echo = echoRef.current;
      const live = talkRef.current !== null || Date.now() < echo.until;
      return live && !isUserSpeech(heard, echo.text);
    };
    recognition.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const heard = result[0].transcript;
        if (result.isFinal) {
          if (isEcho(heard)) continue;
          setHearing("");
          void askRef.current(heard);
        } else interim += heard;
      }
      if (!interim.trim() || isEcho(interim)) return;
      if (talkRef.current) interruptRef.current();
      setHearing(interim);
    };
    recognition.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        micWanted.current = false;
        setMicOn(false);
        add({ speaker: "Sistema", text: "El navegador no dio permiso para usar el micrófono." });
      }
    };
    recognition.onend = () => {
      recognitionRef.current = null;
      if (micWanted.current) startRecognition();
    };
    recognitionRef.current = recognition;
    try {
      recognition.start();
    } catch {
      recognitionRef.current = null;
    }
  }

  function pauseListening() {
    recognitionRef.current?.abort();
    recognitionRef.current = null;
  }

  function toggleMic() {
    if (!canListen) {
      add({ speaker: "Sistema", text: "Este navegador no reconoce voz. Usá Chrome o Edge, o escribí en el chat." });
      return;
    }
    const next = !micWanted.current;
    micWanted.current = next;
    setMicOn(next);
    if (next) startRecognition();
    else {
      pauseListening();
      setHearing("");
    }
  }

  async function toggleCam() {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      setCamOn(false);
      return;
    }
    try {
      streamRef.current = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 360 }, audio: false });
      setCamOn(true);
    } catch {
      add({ speaker: "Sistema", text: "No se pudo abrir la cámara (permiso denegado o no hay cámara)." });
    }
  }

  useEffect(() => {
    // El recuadro "Tú" cambia de lugar entre vistas: se reengancha el video si el elemento es nuevo.
    if (camOn && videoRef.current && streamRef.current && videoRef.current.srcObject !== streamRef.current) videoRef.current.srcObject = streamRef.current;
  });

  function toggleHand() {
    const next = !handRef.current;
    handRef.current = next;
    setHand(next);
    if (next) {
      // Mano levantada: quien habla se calla en el acto, da la palabra y espera.
      const cut = interrupt();
      const agentId = cut?.agentId ?? (pausedRef.current ? focus : "gate");
      const who = cut?.who ?? byId[agentId]?.name ?? "Z-Gate";
      if (canListen && !micWanted.current) toggleMic();
      void aside(agentId, who, cut ? pick(["Sí, dime.", "Claro, adelante.", "Te escucho."]) : pick(["Adelante, te escucho.", "Sí, dime."]));
    } else if ((pausedRef.current || backlogRef.current) && !asking) {
      // Bajó la mano sin preguntar nada: se sigue donde se quedó.
      void resume();
    }
  }

  function lowerHand() {
    handRef.current = false;
    setHand(false);
  }

  function react(emoji: string) {
    const id = Date.now() + Math.random();
    setReactions((current) => [...current, { id, emoji, left: 10 + Math.random() * 70 }]);
    window.setTimeout(() => setReactions((current) => current.filter((item) => item.id !== id)), 2600);
    setReactOpen(false);
  }

  async function toggleFullscreen() {
    if (document.fullscreenElement) await document.exitFullscreen().catch(() => undefined);
    else await roomRef.current?.requestFullscreen().catch(() => undefined);
  }

  // Atajos de Meet: Ctrl+D micrófono, Ctrl+E cámara, Ctrl+Alt+H mano. Esc corta la voz.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = (event.target as HTMLElement)?.tagName === "INPUT";
      if (event.ctrlKey && !event.altKey && event.key.toLowerCase() === "d") {
        event.preventDefault();
        toggleMic();
      } else if (event.ctrlKey && !event.altKey && event.key.toLowerCase() === "e") {
        event.preventDefault();
        void toggleCam();
      } else if (event.ctrlKey && event.altKey && event.key.toLowerCase() === "h") {
        event.preventDefault();
        toggleHand();
      } else if (event.key === "Escape" && !typing && !document.fullscreenElement) {
        // Esc = "esperá": pausa, no borra lo pendiente.
        interrupt();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  async function exportPdf() {
    setExporting(true);
    try {
      const response = await fetch("/api/v1/meeting/report", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ limit, transcript: transcript.slice(-200).map((line) => ({ speaker: line.speaker.slice(0, 60), text: line.text.slice(0, 2000) })) }),
      });
      if (!response.ok) throw new ApiError(response.status, response.statusText);
      const blob = await response.blob();
      const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") || "")?.[1] || "informe-agentes-z.pdf";
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = name;
      anchor.click();
      URL.revokeObjectURL(url);
      add({ speaker: "Sistema", text: `Informe generado: ${name}` });
    } catch (reason) {
      add({ speaker: "Sistema", text: `No se pudo generar el PDF: ${meetingError(reason, "error")}` });
    } finally {
      setExporting(false);
    }
  }

  function leave() {
    stopSpeaking();
    micWanted.current = false;
    pauseListening();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    if (document.fullscreenElement) void document.exitFullscreen();
    navigate("/app");
  }

  // ---------------------------------------------------------------- render

  const focusAgent = byId[focus] ?? agents[0];
  const screenAgent = screen && screen !== "overview" ? byId[screen] ?? null : null;
  const sharing = screen !== null;
  const userTile = (
    <UserTile camOn={camOn} micOn={micOn} hand={hand} hearing={hearing} videoRef={videoRef} reactions={reactions} />
  );

  return (
    <div
      ref={roomRef}
      className={`flex flex-col bg-[#080C1C] text-slate-100 ${fullscreen ? "h-[100dvh]" : "-mx-4 -my-6 min-h-[calc(100dvh-4rem)] sm:mx-0 sm:my-0 sm:rounded-2xl sm:shadow-card lg:h-[calc(100dvh-7rem)] lg:min-h-[34rem]"}`}
    >
      <style>{`@keyframes zr-float{0%{transform:translateY(0) scale(.8);opacity:0}15%{opacity:1}100%{transform:translateY(-160px) scale(1.25);opacity:0}}`}</style>
      {voiceNotice ? (
        <div role="status" className="flex items-center justify-between gap-3 bg-amber-500/15 px-4 py-1.5 text-xs text-amber-200">
          <span>
            Voz ElevenLabs inactiva: {voiceNotice}. Hablan con la voz del navegador.
            {provider === "browser" ? " Después de agregarla, reiniciá el backend (.\\scripts\\dev.ps1)." : ""}
          </span>
          <button type="button" onClick={() => setVoiceNotice(null)} className="shrink-0 rounded px-1.5 hover:bg-white/10" aria-label="Cerrar aviso">×</button>
        </div>
      ) : null}
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-3 py-2 sm:gap-3 sm:px-4 sm:py-2.5">
        <div className="flex min-w-0 items-center gap-2 sm:gap-3">
          <span className="flex shrink-0 items-center gap-1.5 rounded-md bg-rose-600/90 px-2 py-0.5 text-[11px] font-bold tracking-wide">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-white" />
            <span className="hidden sm:inline">TRANSCRIBIENDO</span>
            <span className="sm:hidden">REC</span>
          </span>
          <div className="min-w-0">
            <h1 className="truncate font-display text-sm font-semibold leading-tight sm:text-base">Sala de agentes Z</h1>
            <p className="truncate text-[11px] text-slate-400">
              {clock(elapsed)} · {briefing ? `${briefing.summary.runs_total} ejecuciones` : "cargando análisis…"}
              <span className="hidden sm:inline"> · voz {provider === "elevenlabs" ? "ElevenLabs" : "del navegador"}</span>
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5 text-xs sm:gap-2">
          <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} aria-label="Ejecuciones a analizar" className="rounded-lg border border-white/15 bg-white/5 px-2 py-1 text-slate-100">
            <option value={10}>últimas 10</option>
            <option value={30}>últimas 30</option>
            <option value={100}>últimas 100</option>
          </select>
          <div className="flex overflow-hidden rounded-lg border border-white/15">
            <button type="button" onClick={() => setLayout("speaker")} title="Vista orador" aria-pressed={layout === "speaker"} className={`px-2 py-1 ${layout === "speaker" ? "bg-white/15" : "hover:bg-white/10"}`}>
              <UserSquare2 size={15} />
            </button>
            <button type="button" onClick={() => setLayout("grid")} title="Vista mosaico" aria-pressed={layout === "grid"} className={`px-2 py-1 ${layout === "grid" ? "bg-white/15" : "hover:bg-white/10"}`}>
              <LayoutGrid size={15} />
            </button>
          </div>
          <button type="button" onClick={() => setScreen((s) => (s ? null : focus === "gate" ? "overview" : focus))} title={sharing ? "Dejar de mostrar gráficos" : "Mostrar gráficos"} aria-pressed={sharing} className={`rounded-lg border border-white/15 px-2 py-1 ${sharing ? "bg-white/15" : "hover:bg-white/10"}`}>
            <MonitorUp size={15} />
          </button>
          <button type="button" onClick={() => void toggleFullscreen()} title={fullscreen ? "Salir de pantalla completa" : "Pantalla completa"} className="rounded-lg border border-white/15 px-2 py-1 hover:bg-white/10">
            {fullscreen ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
          </button>
          <span className="hidden items-center gap-1 rounded-full bg-white/10 px-2 py-1 text-slate-300 sm:flex">
            <Users size={14} /> {agents.length + 1}
          </span>
        </div>
      </header>

      {error ? <p className="m-4 rounded-lg bg-rose-500/15 px-3 py-2 text-sm text-rose-200">{error}</p> : null}

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <section className="relative flex min-h-0 min-w-0 flex-1 flex-col gap-2 p-2 sm:gap-3 sm:p-3 lg:overflow-y-auto">
          {layout === "speaker" && focusAgent ? (
            <div className="flex min-h-0 flex-1 flex-col gap-2 sm:gap-3 xl:flex-row">
              <div className="grid min-h-0 flex-1 gap-2 sm:gap-3 md:min-h-[18rem] md:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
                <AgentTile agent={focusAgent} speaking={speaking === focusAgent.id} level={level} large />
                {sharing ? (
                  <div className="flex min-h-[17rem] min-w-0 md:min-h-0">
                    <SharedScreen agent={screenAgent} overview={screen === "overview" ? overview : null} />
                  </div>
                ) : null}
              </div>
              {/* Tira de participantes: scroll horizontal en celular, 6 columnas en tablet, columna en escritorio ancho. */}
              <div className="-mx-2 flex shrink-0 snap-x gap-2 overflow-x-auto px-2 pb-1 sm:mx-0 sm:grid sm:grid-cols-6 sm:overflow-visible sm:px-0 sm:pb-0 xl:w-44 xl:grid-cols-1 xl:overflow-y-auto">
                {agents.filter((agent) => agent.id !== focusAgent.id).map((agent) => (
                  <button key={agent.id} type="button" onClick={() => { setFocus(agent.id); if (sharing) setScreen(agent.id); }} className="w-28 shrink-0 snap-start text-left sm:w-auto" title={`Ver a ${agent.name}`}>
                    <AgentTile agent={agent} speaking={speaking === agent.id} level={level} />
                  </button>
                ))}
                <div className="w-28 shrink-0 snap-start sm:w-auto">{userTile}</div>
              </div>
            </div>
          ) : (
            <div className="grid flex-1 auto-rows-min grid-cols-2 gap-2 sm:gap-3 md:grid-cols-3">
              {agents.map((agent) => (
                <AgentTile key={agent.id} agent={agent} speaking={speaking === agent.id} level={level} />
              ))}
              {userTile}
            </div>
          )}

          {(captionsOn && (caption || asking)) || (paused && !caption && !asking) ? (
            <div className="pointer-events-none absolute inset-x-2 bottom-2 z-10 mx-auto max-w-3xl rounded-xl bg-black/80 px-3 py-2 text-center text-xs leading-relaxed shadow-lg backdrop-blur sm:inset-x-6 sm:bottom-6 sm:px-4 sm:py-3 sm:text-sm">
              {asking ? (
                <span className="inline-flex items-center gap-2 text-slate-300"><Loader2 size={14} className="animate-spin" /> Los agentes están revisando las ejecuciones…</span>
              ) : !caption && paused ? (
                <span className="inline-flex flex-wrap items-center justify-center gap-x-2 text-slate-300">
                  <Pause size={14} className="text-amber-300" /> <b className="text-slate-100">{paused}</b> hizo una pausa y te escucha.
                  <span>Decí «continuá», bajá la mano o tocá Continuar.</span>
                </span>
              ) : (
                <p className="line-clamp-3">
                  <span className="font-semibold" style={{ color: agents.find((a) => a.name === caption?.who)?.color }}>{caption?.who}: </span>
                  {caption?.text}
                </p>
              )}
            </div>
          ) : null}
        </section>

        {panel ? <div className="fixed inset-0 z-30 bg-black/55 lg:hidden" onClick={() => setPanel(null)} aria-hidden /> : null}
        {panel ? (
          <aside className="fixed inset-x-0 bottom-0 z-40 flex h-[75dvh] flex-col rounded-t-2xl border-t border-white/10 bg-[#0D1328] shadow-2xl lg:static lg:z-auto lg:h-auto lg:min-h-0 lg:w-96 lg:rounded-none lg:border-l lg:border-t-0 lg:shadow-none">
            <div className="mx-auto mt-2 h-1 w-10 rounded-full bg-white/20 lg:hidden" aria-hidden />
            <div className="flex items-center border-b border-white/10 text-sm">
              <button type="button" onClick={() => setPanel("chat")} className={`flex-1 px-3 py-2 font-semibold ${panel === "chat" ? "border-b-2 border-accent-2 text-white" : "text-slate-400"}`}>
                Conversación
              </button>
              <button type="button" onClick={() => setPanel("analysis")} className={`flex-1 px-3 py-2 font-semibold ${panel === "analysis" ? "border-b-2 border-accent-2 text-white" : "text-slate-400"}`}>
                Análisis
              </button>
              <button type="button" onClick={() => setPanel(null)} aria-label="Cerrar panel" className="mx-1 rounded-lg p-2 text-slate-400 hover:bg-white/10 lg:hidden">
                <X size={16} />
              </button>
            </div>
            {panel === "chat" ? (
              <>
                <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-sm">
                  {!transcript.length ? (
                    <p className="text-slate-400">
                      Presioná <b className="text-slate-200">Presentar análisis</b> para que cada agente explique las ejecuciones, o preguntá directamente. Atajos: <kbd className="rounded bg-white/10 px-1">Ctrl+D</kbd> micrófono, <kbd className="rounded bg-white/10 px-1">Ctrl+E</kbd> cámara, <kbd className="rounded bg-white/10 px-1">Ctrl+Alt+H</kbd> mano, <kbd className="rounded bg-white/10 px-1">Esc</kbd> pausa. Si hablás o levantás la mano, el agente se calla; decí «continuá» para que siga.
                    </p>
                  ) : null}
                  {transcript.map((line) => {
                    const agent = line.agentId ? byId[line.agentId] : undefined;
                    return (
                      <div key={line.id} className="flex gap-2">
                        {agent ? (
                          <img src={`/agents/${agent.photo}`} alt="" className="mt-0.5 h-7 w-7 shrink-0 rounded-full object-cover" />
                        ) : (
                          <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${line.speaker === "Tú" ? "bg-accent" : "bg-slate-600"}`}>
                            {line.speaker === "Tú" ? "Tú" : "i"}
                          </span>
                        )}
                        <div className="min-w-0">
                          <p className="text-xs font-semibold" style={{ color: agent?.color }}>{line.speaker}</p>
                          <p className="whitespace-pre-wrap break-words text-slate-200">{line.text}</p>
                        </div>
                      </div>
                    );
                  })}
                  {followups.length && !asking ? (
                    <div className="flex flex-wrap gap-2 pt-1">
                      {followups.map((q) => (
                        <button key={q} type="button" onClick={() => void ask(q)} className="rounded-full border border-white/15 px-3 py-1 text-xs text-slate-200 hover:bg-white/10">
                          {q}
                        </button>
                      ))}
                    </div>
                  ) : null}
                  <div ref={chatEnd} />
                </div>
                <form
                  className="flex gap-2 border-t border-white/10 p-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const text = draft;
                    setDraft("");
                    void ask(text);
                  }}
                >
                  <input
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    maxLength={500}
                    placeholder="Preguntale a los agentes…"
                    className="min-w-0 flex-1 rounded-lg border border-white/15 bg-white/5 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-accent-2"
                  />
                  <button type="submit" disabled={!draft.trim() || asking} aria-label="Enviar" className="rounded-lg bg-accent px-3 text-white disabled:opacity-40">
                    <Send size={16} />
                  </button>
                </form>
              </>
            ) : (
              <AnalysisPanel briefing={briefing} />
            )}
          </aside>
        ) : null}
      </div>

      {/* Fija abajo mientras se hace scroll (en celular la sala es más alta que la pantalla), como en Meet. */}
      <footer className="sticky bottom-0 z-20 flex flex-wrap items-center justify-center gap-1.5 border-t border-white/10 bg-[#080C1C]/95 px-2 py-2.5 backdrop-blur sm:gap-2 sm:rounded-b-2xl sm:px-3 sm:py-3 lg:static">

        <RoundButton label={micOn ? "Silenciar micrófono (Ctrl+D)" : "Activar micrófono (Ctrl+D)"} active={micOn} danger={!micOn} onClick={toggleMic}>
          {micOn ? <Mic size={18} /> : <MicOff size={18} />}
        </RoundButton>
        <RoundButton label={camOn ? "Apagar cámara (Ctrl+E)" : "Encender cámara (Ctrl+E)"} active={camOn} danger={!camOn} onClick={() => void toggleCam()}>
          {camOn ? <Video size={18} /> : <VideoOff size={18} />}
        </RoundButton>
        {presenting || speaking ? (
          <button type="button" onClick={stopSpeaking} aria-label="Detener" className="flex h-10 items-center gap-2 rounded-full bg-white/10 px-3 text-sm font-semibold hover:bg-white/20 sm:h-11 sm:px-4">
            <Square size={16} /> <span className="hidden sm:inline">Detener</span>
          </button>
        ) : paused ? (
          <button type="button" onClick={() => void resume()} aria-label="Continuar" className="flex h-10 items-center gap-2 rounded-full bg-accent px-3 text-sm font-semibold hover:bg-accent-2 sm:h-11 sm:px-4">
            <Play size={16} /> <span className="hidden min-[400px]:inline">Continuar</span>
          </button>
        ) : (
          <button type="button" onClick={() => void present()} disabled={!briefing} aria-label="Presentar análisis" className="flex h-10 items-center gap-2 rounded-full bg-accent px-3 text-sm font-semibold hover:bg-accent-2 disabled:opacity-40 sm:h-11 sm:px-4">
            <Play size={16} /> <span className="hidden min-[400px]:inline">Presentar</span><span className="hidden sm:inline"> análisis</span>
          </button>
        )}
        <RoundButton label={hand ? "Bajar la mano (Ctrl+Alt+H)" : "Levantar la mano (Ctrl+Alt+H)"} active={hand} onClick={toggleHand}>
          <Hand size={18} className={hand ? "text-amber-300" : ""} />
        </RoundButton>
        <div className="relative hidden sm:block">
          <RoundButton label="Reacciones" active={reactOpen} onClick={() => setReactOpen((v) => !v)}>
            <SmilePlus size={18} />
          </RoundButton>
          {reactOpen ? (
            <div className="absolute bottom-14 left-1/2 z-20 flex -translate-x-1/2 gap-1 rounded-full bg-[#1A2240] p-1.5 shadow-lg ring-1 ring-white/10">
              {REACTIONS.map((emoji) => (
                <button key={emoji} type="button" onClick={() => react(emoji)} className="flex h-9 w-9 items-center justify-center rounded-full text-xl hover:bg-white/10" aria-label={`Reaccionar ${emoji}`}>
                  {emoji}
                </button>
              ))}
            </div>
          ) : null}
        </div>
        <RoundButton className="hidden sm:flex" label={captionsOn ? "Ocultar subtítulos" : "Mostrar subtítulos"} active={captionsOn} onClick={() => setCaptionsOn((v) => !v)}>
          <Captions size={18} />
        </RoundButton>
        <RoundButton label="Conversación" active={panel === "chat"} onClick={() => setPanel((p) => (p === "chat" ? null : "chat"))}>
          <MessageSquare size={18} />
        </RoundButton>
        <RoundButton className="hidden sm:flex" label="Análisis" active={panel === "analysis"} onClick={() => setPanel((p) => (p === "analysis" ? null : "analysis"))}>
          <BarChart3 size={18} />
        </RoundButton>
        <button type="button" onClick={() => void exportPdf()} disabled={!briefing || exporting} className="hidden h-11 items-center gap-2 rounded-full bg-white/10 px-4 text-sm font-semibold hover:bg-white/20 disabled:opacity-40 sm:flex">
          {exporting ? <Loader2 size={16} className="animate-spin" /> : <FileDown size={16} />} Informe PDF
        </button>
        {/* En celular: subtítulos, análisis, reacciones e informe van a "Más". */}
        <div className="relative sm:hidden">
          <RoundButton label="Más opciones" active={moreOpen} onClick={() => setMoreOpen((v) => !v)}>
            <MoreHorizontal size={18} />
          </RoundButton>
          {moreOpen ? (
            <div className="absolute bottom-12 right-0 z-30 w-56 rounded-xl bg-[#1A2240] p-1.5 text-sm shadow-lg ring-1 ring-white/10">
              <div className="mb-1 flex justify-between border-b border-white/10 px-1 pb-1.5">
                {REACTIONS.map((emoji) => (
                  <button key={emoji} type="button" onClick={() => { react(emoji); setMoreOpen(false); }} className="flex h-8 w-8 items-center justify-center rounded-full text-lg hover:bg-white/10" aria-label={`Reaccionar ${emoji}`}>
                    {emoji}
                  </button>
                ))}
              </div>
              <MenuItem onClick={() => { setCaptionsOn((v) => !v); setMoreOpen(false); }}>
                <Captions size={16} /> {captionsOn ? "Ocultar subtítulos" : "Mostrar subtítulos"}
              </MenuItem>
              <MenuItem onClick={() => { setPanel("analysis"); setMoreOpen(false); }}>
                <BarChart3 size={16} /> Análisis
              </MenuItem>
              <MenuItem disabled={!briefing || exporting} onClick={() => { void exportPdf(); setMoreOpen(false); }}>
                {exporting ? <Loader2 size={16} className="animate-spin" /> : <FileDown size={16} />} Informe PDF
              </MenuItem>
            </div>
          ) : null}
        </div>
        <button type="button" onClick={leave} aria-label="Salir de la sala" title="Salir de la sala" className="flex h-10 w-12 items-center justify-center rounded-full bg-rose-600 hover:bg-rose-500 sm:h-11 sm:w-14">
          <PhoneOff size={18} />
        </button>
      </footer>
      {!canSpeak || !canListen ? (
        <p className="px-4 pb-3 text-center text-xs text-slate-500">
          {!canListen ? "El reconocimiento de voz necesita Chrome o Edge; el chat escrito funciona en cualquier navegador. " : ""}
          {!canSpeak ? "Este navegador no tiene síntesis de voz: las respuestas se muestran como subtítulos." : ""}
        </p>
      ) : null}
    </div>
  );
}

function AgentTile({ agent, speaking, level, large }: { agent: MeetingAgent; speaking: boolean; level: number; large?: boolean }) {
  const glow = speaking ? 0.35 + level * 0.65 : 0;
  return (
    <div
      className={`relative overflow-hidden rounded-xl bg-[#080C1C] ring-1 ring-white/10 transition-shadow duration-150 ${large ? "aspect-video md:aspect-auto md:h-full md:min-h-[14rem]" : "aspect-video"}`}
      style={speaking ? { boxShadow: `0 0 0 ${2 + level * 2}px ${agent.color}, 0 0 ${12 + glow * 30}px ${agent.color}${Math.round(glow * 200).toString(16).padStart(2, "0")}` } : undefined}
    >
      <img
        src={`/agents/${agent.photo}`}
        alt={agent.name}
        className="h-full w-full object-contain transition-transform duration-150"
        style={{ transform: speaking ? `scale(${1.03 + level * 0.04})` : undefined }}
      />
      <span className={`absolute bottom-2 left-2 flex items-center gap-1.5 rounded-md bg-black/60 px-2 py-0.5 font-semibold ${large ? "text-sm" : "text-[11px]"}`}>
        {speaking ? <SoundBars color={agent.color} level={level} /> : <span className={`h-2 w-2 rounded-full ${agent.status === "warn" ? "bg-amber-400" : agent.status === "ok" ? "bg-emerald-400" : "bg-slate-500"}`} />}
        {agent.name}
      </span>
      {large ? <span className="absolute right-2 top-2 rounded-md bg-black/50 px-2 py-0.5 text-[11px] text-slate-300">{agent.role}</span> : null}
    </div>
  );
}

function UserTile({ camOn, micOn, hand, hearing, videoRef, reactions }: { camOn: boolean; micOn: boolean; hand: boolean; hearing: string; videoRef: React.RefObject<HTMLVideoElement>; reactions: Reaction[] }) {
  return (
    <div className={`relative flex aspect-video items-center justify-center overflow-visible rounded-xl bg-slate-800 ring-1 ${hand ? "ring-2 ring-amber-300" : "ring-white/10"}`}>
      <div className="absolute inset-0 overflow-hidden rounded-xl">
        {camOn ? <video ref={videoRef} autoPlay playsInline muted className="h-full w-full -scale-x-100 object-cover" /> : null}
      </div>
      {!camOn ? <div className="flex h-12 w-12 items-center justify-center rounded-full bg-accent text-lg font-semibold">Tú</div> : null}
      {hand ? (
        <span className="absolute right-2 top-2 flex h-7 w-7 animate-bounce items-center justify-center rounded-full bg-amber-300 text-slate-900">
          <Hand size={15} />
        </span>
      ) : null}
      <span className="absolute bottom-2 left-2 flex items-center gap-1 rounded-md bg-black/60 px-2 py-0.5 text-[11px] font-semibold">
        {micOn ? <Mic size={12} className="text-emerald-300" /> : <MicOff size={12} className="text-rose-300" />} Tú
      </span>
      {hearing ? <span className="absolute inset-x-2 top-2 truncate rounded-md bg-black/60 px-2 py-0.5 text-xs italic text-slate-200">{hearing}</span> : null}
      {reactions.map((item) => (
        <span key={item.id} className="pointer-events-none absolute bottom-6 z-30 text-3xl" style={{ left: `${item.left}%`, animation: "zr-float 2.5s ease-out forwards" }}>
          {item.emoji}
        </span>
      ))}
    </div>
  );
}

function SoundBars({ color, level }: { color: string; level: number }) {
  const heights = [0.55, 1, 0.75].map((h) => Math.max(25, Math.round(h * (35 + level * 65))));
  return (
    <span className="flex h-3 items-end gap-[2px]" aria-label="hablando">
      {heights.map((height, i) => (
        <span key={i} className="w-[3px] rounded-sm transition-all duration-100" style={{ backgroundColor: color, height: `${height}%` }} />
      ))}
    </span>
  );
}

function RoundButton({ label, active, danger, onClick, children, className = "flex" }: { label: string; active?: boolean; danger?: boolean; onClick: () => void; children: React.ReactNode; className?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      aria-pressed={active}
      className={`${className} h-10 w-10 items-center justify-center rounded-full transition-colors sm:h-11 sm:w-11 ${danger ? "bg-rose-600/90 hover:bg-rose-500" : active ? "bg-accent-2 hover:bg-accent" : "bg-white/10 hover:bg-white/20"}`}
    >
      {children}
    </button>
  );
}

function AnalysisPanel({ briefing }: { briefing: Briefing | null }) {
  if (!briefing) return <p className="p-3 text-sm text-slate-400">Cargando…</p>;
  const color = { alta: "text-rose-300", media: "text-amber-300", baja: "text-sky-300" };
  return (
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3 text-sm">
      <p className="text-slate-300">{briefing.overview}</p>
      <div className="grid grid-cols-3 gap-2 text-center">
        <Kpi label="Ejecuciones" value={String(briefing.summary.runs_total)} />
        <Kpi label="Éxito medio" value={pct(briefing.summary.mean_success)} />
        <Kpi label="Gate PASS" value={`${briefing.summary.gate.PASS ?? 0}/${Object.values(briefing.summary.gate).reduce((a, b) => a + b, 0)}`} />
      </div>
      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Recomendaciones</h3>
        <ol className="space-y-2">
          {briefing.recommendations.map((item, index) => (
            <li key={index} className="rounded-lg bg-white/5 p-2">
              <span className={`text-[10px] font-bold uppercase ${color[item.priority]}`}>{item.priority}</span>
              <span className="text-[10px] text-slate-400"> · {item.agent}</span>
              <p className="text-slate-200">{item.text}</p>
            </li>
          ))}
        </ol>
      </div>
      {briefing.runs.length ? (
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Ejecuciones recientes</h3>
          <ul className="space-y-1 text-xs">
            {briefing.runs.slice(0, 8).map((run) => (
              <li key={run.id} className="flex items-center justify-between gap-2">
                <Link to={`/app/runs/${run.id}`} className="truncate text-sky-300 hover:underline">{run.name}</Link>
                <span className="shrink-0 text-slate-400">{pct(run.success)}{run.gate ? ` · ${run.gate}` : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <p className="text-[11px] text-slate-500">{briefing.method}</p>
    </div>
  );
}

function Kpi({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-white/5 p-2">
      <p className="text-base font-semibold">{value}</p>
      <p className="text-[10px] text-slate-400">{label}</p>
    </div>
  );
}

/** Traduce errores de red a algo accionable: el caso típico es un backend viejo o caído. */
function meetingError(reason: unknown, fallback: string): string {
  const message = reason instanceof Error ? reason.message : "";
  if (/failed to fetch|networkerror|load failed/i.test(message)) {
    return "No hay conexión con el backend (puerto 8000). Levantá los servicios con .\\scripts\\dev.ps1 y volvé a intentar.";
  }
  if (/origin no permitido/i.test(message)) {
    return `La API no acepta esta dirección (${window.location.origin}). Abrí la consola en http://127.0.0.1:5173 o agregá este origen a CORS_ORIGINS en .env.`;
  }
  if (/not found|404/i.test(message)) {
    return "El backend que está corriendo no tiene la sala de agentes (es una versión anterior). Reinicialo con .\\scripts\\dev.ps1.";
  }
  return message || fallback;
}

function MenuItem({ onClick, disabled, children }: { onClick: () => void; disabled?: boolean; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-slate-200 hover:bg-white/10 disabled:opacity-40">
      {children}
    </button>
  );
}
