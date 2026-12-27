import { useEffect, useState } from "react";

const query = "(prefers-reduced-motion: reduce)";
/** People who turned animations off see every end state at once. */
export const calm = () => matchMedia(query).matches;

/** Counts how far a short story has got: 0, 1, 2… Starts again when `key` changes. */
export function useStory(delays: number[], key: unknown) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (calm()) return setStep(delays.length);
    setStep(0);
    let at = 0;
    const timers = delays.map((wait, i) => setTimeout(() => setStep(i + 1), at += wait));
    return () => timers.forEach(clearTimeout);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the delays are fixed
  }, [key]);
  return step;
}
