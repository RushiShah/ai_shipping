import { useEffect, useState } from "react";

/** While `active`, reload every 2 seconds. True once that has gone on for a minute. */
export function usePoll(reload: () => void, active: boolean): boolean {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!active) return;
    const tick = setInterval(reload, 2000);
    const late = setTimeout(() => setSlow(true), 60_000);
    return () => {
      clearInterval(tick);
      clearTimeout(late);
      setSlow(false);
    };
  }, [active, reload]);
  return active && slow;
}
