import { type KeyboardEvent, useId, useMemo, useState } from "react";

type Props = { label: string; road: string; roadNames: string[]; onRoad: (road: string) => void };

/** Suggests roads while you type. `roadNames` has the biggest roads first, so those come up first. */
export function RoadField({ label, road, roadNames, onRoad }: Props) {
  const [typed, setTyped] = useState<string | null>(null); // null = not searching
  const [marked, setMarked] = useState(0);
  const list = useId();

  const found = useMemo(() => {
    if (typed === null) return [];
    const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
    const fits = roadNames.filter((name) => words.every((word) => name.toLowerCase().includes(word)));
    const starts = (name: string) => name.toLowerCase().startsWith(words.join(" "));
    return [...fits.filter(starts), ...fits.filter((name) => !starts(name))].slice(0, 7);
  }, [typed, roadNames]);

  function search(text: string) {
    setTyped(text);
    setMarked(0);
  }

  function choose(name: string | undefined) {
    if (name) onRoad(name);
    setTyped(null);
  }

  function onKeyDown(e: KeyboardEvent) {
    if (typed === null) {
      if (e.key === "ArrowDown") search("");
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const step = e.key === "ArrowDown" ? 1 : -1;
      setMarked((marked + step + found.length) % Math.max(1, found.length));
    } else if (e.key === "Enter") {
      choose(found[marked]);
    } else if (e.key === "Escape") {
      e.stopPropagation(); // close the list, not the drawer
      setTyped(null);
    } else return;
    e.preventDefault();
  }

  return (
    <div className="road-field">
      <label htmlFor={`${list}-input`}>{label}</label>
      <input
        id={`${list}-input`}
        role="combobox"
        aria-expanded={typed !== null}
        aria-controls={list}
        aria-activedescendant={found[marked] && `${list}-${marked}`}
        aria-autocomplete="list"
        autoComplete="off"
        spellCheck={false}
        placeholder="Type a name, or tap the map"
        value={typed ?? road}
        onFocus={() => search("")}
        onClick={() => typed === null && search("")}
        onChange={(e) => search(e.target.value)}
        onBlur={() => setTyped(null)}
        onKeyDown={onKeyDown}
      />
      {typed !== null && (
        <ul id={list} role="listbox" aria-label="Roads">
          {!typed && <li className="note" role="presentation">Biggest roads</li>}
          {found.map((name, i) => (
            <li
              key={name}
              id={`${list}-${i}`}
              role="option"
              aria-selected={i === marked}
              onPointerEnter={() => setMarked(i)}
              onMouseDown={(e) => e.preventDefault()} // keep the field focused until the click
              onClick={(e) => {
                choose(name);
                (e.currentTarget.closest(".road-field")?.querySelector("input") as HTMLInputElement).blur();
              }}
            >
              {name}
            </li>
          ))}
          {found.length === 0 && <li className="note" role="presentation">No road with that name</li>}
        </ul>
      )}
    </div>
  );
}
