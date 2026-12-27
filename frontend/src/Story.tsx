import { useState } from "react";
import { useStory } from "./motion";

/* The lines are the agent's real ones, shortened. */
const TALKS = {
  hinglish: ["Hinglish", "Hamare courier ka aapse contact nahi ho paya. Aapke liye kaunsa din aur time theek rahega?",
    "kal shaam ko bhej do", "Hum parcel ki delivery Mangalvaar, shaam ko karenge. Kya main ise confirm kar doon?", "haan",
    "Ho gaya! Parcel ki delivery Mangalvaar, shaam ko hogi."],
  ta: ["தமிழ்", "எங்கள் கூரியரால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. உங்களுக்கு எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    "நாளை மாலை", "பார்சலை செவ்வாய், மாலை டெலிவரி செய்வோம். உறுதி செய்யலாமா?", "ஆம்",
    "முடிந்தது! பார்சல் செவ்வாய், மாலை டெலிவரி செய்யப்படும்."],
  hi: ["हिन्दी", "हमारे कूरियर का आपसे संपर्क नहीं हो पाया। आपके लिए कौन सा दिन और समय ठीक रहेगा?",
    "कल शाम को भेज दो", "हम पार्सल की डिलीवरी मंगलवार, शाम को करेंगे। क्या मैं इसे पक्का कर दूँ?", "हाँ",
    "हो गया! पार्सल की डिलीवरी मंगलवार, शाम को होगी।"],
  en: ["English", "Our courier couldn't reach you. Which day suits you, and what time?",
    "tomorrow evening", "We'll deliver your parcel on Tuesday, evening. Shall I confirm?", "yes",
    "Done! Your parcel will be delivered on Tuesday, evening."],
};
type Talk = keyof typeof TALKS;
const DELAYS = [500, 1500, 1300, 1700, 1200];

/** The start page's one big moment: a failed delivery turns into a booking. Plays once. */
export function Story() {
  const [play, setPlay] = useState<{ talk: Talk; time: number }>({ talk: "hinglish", time: 0 });
  const step = useStory(DELAYS, play);
  const lines = TALKS[play.talk].slice(1);
  const done = step === DELAYS.length;
  return (
    <figure className={done ? "story done" : "story"}>
      <div className="fate"><b>{done ? "Booked once" : "Delivery failed"}</b><span>{done ? "Tuesday, evening" : "Customer not reachable"}</span></div>
      <div className="route" aria-hidden="true"><i style={{ transform: `scaleX(${step / DELAYS.length})` }} />
        <u style={{ left: `${(step / DELAYS.length) * 100}%` }} /></div>
      <div className="lines" lang={play.talk === "hinglish" ? "hi-Latn" : play.talk}>
        {lines.slice(0, step).map((line, i) => <p key={`${play.time}-${i}`} className={i % 2 ? "them" : "us"}>{line}</p>)}
      </div>
      <figcaption>
        {(Object.keys(TALKS) as Talk[]).map((t) => (
          <button key={t} data-hold aria-pressed={play.talk === t} onClick={() => setPlay({ talk: t, time: play.time + 1 })}>{TALKS[t][0]}</button>))}
      </figcaption>
    </figure>
  );
}
