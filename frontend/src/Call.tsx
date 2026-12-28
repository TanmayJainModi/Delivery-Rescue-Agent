import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { Mark } from "./Page";
import "./call.css";

type Turn = { call: string; heard: string; text: string; audio: string | null; ended: boolean };
type Step = "ringing" | "connecting" | "speaking" | "listening" | "thinking" | "over";
const SAYS: Record<Step, string> = { ringing: "Incoming call", connecting: "Connecting", speaking: "Speaking",
  listening: "Listening. Speak now", thinking: "One moment", over: "Call ended" };
const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** Records until they have spoken and then been quiet for a second. Null: they said nothing. */
async function listen(stream: MediaStream, sound: AudioContext, level: (n: number) => void, stopped: () => boolean) {
  const kind = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((k) => MediaRecorder.isTypeSupported(k));
  const recorder = new MediaRecorder(stream, kind ? { mimeType: kind } : undefined);
  const pieces: Blob[] = [];
  recorder.ondataavailable = (e) => { pieces.push(e.data); };
  const done = new Promise<void>((ready) => { recorder.onstop = () => ready(); });
  const source = sound.createMediaStreamSource(stream), meter = sound.createAnalyser();
  meter.fftSize = 1024;
  source.connect(meter);
  const wave = new Float32Array(meter.fftSize);
  recorder.start();
  const began = performance.now();
  let room = 0.02, loud = 0, spoke = false, lastLoud = began;
  while (!stopped()) {
    await pause(50);
    const now = performance.now();
    meter.getFloatTimeDomainData(wave);
    const volume = Math.sqrt(wave.reduce((sum, x) => sum + x * x, 0) / wave.length);
    level(Math.min(1, volume * 9));
    const speaking = volume > Math.max(0.012, room * 2.5);
    if (!speaking) room = Math.min(room, volume) * 0.9 + volume * 0.1;  // how noisy the room is
    loud = speaking ? loud + 1 : 0;
    if (speaking) lastLoud = now;
    if (loud >= 3) spoke = true;
    if (spoke ? now - lastLoud > 1000 : now - began > 8000) break;
    if (now - began > 20000) break;
  }
  recorder.stop();
  await done;
  source.disconnect();
  level(0);
  return spoke ? new Blob(pieces, { type: recorder.mimeType }) : null;
}

/** The call on top of the chat. Everything said is also written in the chat below. */
export function Call({ id, brand, onClose }: { id: string; brand: string; onClose: () => void }) {
  const [step, setStep] = useState<Step>("ringing");
  const [turn, setTurn] = useState<Turn>();
  const [error, setError] = useState("");
  const [level, setLevel] = useState(0);
  const stopped = useRef(false);
  const callId = useRef("");
  const clean = useRef<() => void>(() => {});
  const player = useRef<HTMLAudioElement>(null);
  const first = useRef<HTMLButtonElement>(null);

  useEffect(() => { first.current?.focus(); }, []);
  useEffect(() => () => { stopped.current = true; clean.current(); }, []);
  useEffect(() => {  // a soft ring. Browsers stay silent until the visitor has clicked something
    if (step !== "ringing") return;
    const sound = new AudioContext();
    const beep = () => [0, .22].forEach((at) => {
      const tone = sound.createOscillator(), volume = sound.createGain(), t = sound.currentTime + at;
      tone.frequency.value = 520;
      volume.gain.setValueAtTime(0, t);
      volume.gain.linearRampToValueAtTime(.12, t + .02);
      volume.gain.exponentialRampToValueAtTime(.001, t + .2);
      tone.connect(volume).connect(sound.destination);
      tone.start(t); tone.stop(t + .21);
    });
    beep();
    const again = setInterval(beep, 1800), missed = setTimeout(onClose, 45000);
    return () => { clearInterval(again); clearTimeout(missed); sound.close(); };
  }, [step, onClose]);

  function play(said: Turn) {
    const audio = player.current!;
    if (!said.audio) return pause(1200 + said.text.length * 45);  // no voice: time to read it
    return new Promise<void>((done) => {
      audio.onended = audio.onerror = audio.onpause = () => done();
      audio.src = `data:audio/mpeg;base64,${said.audio}`;
      audio.play().catch(() => done());
    });
  }

  async function answer() {
    setStep("connecting");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch {
      setError("We can't use your microphone. Allow it in your browser, or answer in the chat.");
      setStep("over");
      api(`/voice/${id}/decline`, {}).catch(() => {});
      return;
    }
    const sound = new AudioContext();
    clean.current = () => {
      stream.getTracks().forEach((t) => t.stop());
      if (sound.state !== "closed") sound.close();
      player.current?.pause();
      clean.current = () => {};
    };
    if (stopped.current) return clean.current();
    try {
      let said = await api<Turn>(`/voice/${id}/answer`, {});
      callId.current = said.call;
      while (!stopped.current) {
        setTurn(said);
        setStep("speaking");
        await play(said);
        if (said.ended || stopped.current) break;
        setStep("listening");
        const words = await listen(stream, sound, setLevel, () => stopped.current);
        if (stopped.current) break;
        setStep("thinking");
        const response = await fetch(`/api/voice/${id}/say?call=${said.call}`, {
          method: "POST", headers: { "Content-Type": words?.type || "audio/webm" }, body: words ?? "" });
        const body = await response.json();
        if (!response.ok) throw new ApiError(typeof body.detail === "string" ? body.detail : "Something went wrong", response.status);
        said = body;
      }
    } catch (e) {
      if (!stopped.current) setError(e instanceof ApiError ? e.message : "The call was cut off. Please answer in the chat.");
    }
    clean.current();
    setStep("over");
  }

  function hangUp() {
    stopped.current = true;
    clean.current();
    if (callId.current) api(`/voice/${id}/hang-up?call=${callId.current}`, {}).catch(() => {});
    onClose();
  }

  function decline() {
    api(`/voice/${id}/decline`, {}).catch(() => {});
    onClose();
  }

  return (
    <div className="call" role="dialog" aria-label="Voice call from Dellivery">
      <audio ref={player} />
      <div className={`call-mark ${step}`} style={{ "--level": level } as React.CSSProperties}><Mark /></div>
      <h2>Dellivery</h2>
      <p className="call-step" role="status">{step === "ringing" ? `Calling about your ${brand} order` : SAYS[step]}</p>
      <div className="call-words">
        {turn?.heard && <p className="call-heard">You: {turn.heard}</p>}
        {turn && <p>{turn.text}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </div>
      {step === "ringing" ? <>
        <p className="call-note">An automated assistant is calling. Your voice is turned into text by a speech service, so please don't say your address or phone number.</p>
        <div className="call-buttons">
          <button className="call-no" onClick={decline}>Decline</button>
          <button className="call-yes" ref={first} onClick={answer}>Answer</button>
        </div></>
        : <div className="call-buttons">{step === "over"
          ? <button className="call-yes" onClick={onClose}>Back to the chat</button>
          : <button className="call-no" onClick={hangUp}>Hang up</button>}</div>}
    </div>
  );
}
