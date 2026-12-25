import { useEffect, useState } from "react";

type Props = { pictures: number; every: number; picture: number; onPicture: (change: (picture: number) => number) => void };

/** Play, pause and move through the morning. The parent remembers which picture is showing. */
export function Player({ pictures, every, picture, onPicture }: Props) {
  const [playing, setPlaying] = useState(() => !matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => onPicture((now) => (now + 1) % pictures), 100);
    return () => clearInterval(timer);
  }, [playing, pictures, onPicture]);

  const minute = `Minute ${Math.floor((picture * every) / 60)}`;
  return (
    <div className="player">
      <button onClick={() => setPlaying(!playing)}>{playing ? "Pause" : "Play"}</button>
      <input
        type="range"
        aria-label="Time"
        aria-valuetext={minute}
        min={0}
        max={pictures - 1}
        value={picture}
        onChange={(e) => {
          const chosen = +e.target.value;
          setPlaying(false);
          onPicture(() => chosen);
        }}
      />
      <output>{minute}</output>
    </div>
  );
}
