import { ScatterplotLayer } from "@deck.gl/layers";
import { MapLibreOverlay } from "@deck.gl/maplibre";
import { setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { memo, type Ref, useMemo, useState } from "react";
import { Layer, Map, type MapRef, Marker, Source, useControl, type ViewState } from "react-map-gl/maplibre";
import type { Film, Light, Line, Spot } from "./api";
import { useMedia, useTheme } from "./theme";

setWorkerUrl(workerUrl);

export type View = Pick<ViewState, "longitude" | "latitude" | "zoom">;

const SIZES = [1, 1.15, 1.3, 1.9]; // flowing, slow, jammed, matatu: what matters most is biggest

type Props = {
  title: string;
  view: View;
  onView: (view: View) => void;
  onPick: (lon: number, lat: number, within: number) => void;
  /** The ends of the new road in the form, and what to do when one is dragged somewhere else */
  start: Spot | null;
  end: Spot | null;
  onDrag: (end: "start" | "end", lon: number, lat: number, within: number) => Promise<void>;
  /** The road that is chosen in the form */
  chosen: Line[];
  /** The road that the film is about. Dashed on the day it is not there: closed, or not built yet. */
  road: Line[];
  look: "dashed" | "solid" | "wide";
  lights: Light[];
  film: Film | null;
  picture: number;
  ref?: Ref<MapRef>;
};

export function TrafficMap({ title, view, onView, onPick, start, end, onDrag, chosen, road, look, lights, film, picture, ref }: Props) {
  const theme = useTheme();
  const touch = useMedia("(pointer: coarse)");
  const counts = film?.counts[picture];
  // How many metres off a tap may be: 8 pixels, or 16 for fingers, which are less exact
  const reach = ((touch ? 16 : 8) * 78_271) / 2 ** view.zoom;
  return (
    <figure>
      <figcaption>
        <b>{title}</b>
        <span>{film && <Counting counts={counts ?? [0, 0, 0, 0]} />}</span>
      </figcaption>
      <div className="map">
        <Map
          {...view}
          ref={ref}
          mapStyle={theme.map}
          minZoom={9}
          maxZoom={17}
          dragRotate={false}
          pitchWithRotate={false}
          touchPitch={false}
          cursor="pointer"
          attributionControl={{ compact: true }}
          onMove={(e) => onView(e.viewState)}
          onClick={(e) => onPick(e.lngLat.lng, e.lngLat.lat, reach)}
        >
          <Road id="chosen" lines={chosen} paint={{ "line-color": theme.ink, "line-width": 11, "line-opacity": 0.22 }} />
          <Road
            key={look} // a dash pattern cannot be switched off, so every look is a layer of its own
            id={look}
            lines={road}
            paint={{ "line-color": theme.ink, "line-width": look === "wide" ? 5 : 2.5, ...(look === "dashed" && { "line-dasharray": [2, 1.4] }) }}
          />
          <Dots film={film} picture={picture} zoom={view.zoom} />
          <Lights lights={lights} size={view.zoom < 12 ? "small" : view.zoom < 14 ? "medium" : "large"} />
          {start && <Pin letter="A" spot={start} onDrop={(lon, lat) => onDrag("start", lon, lat, reach)} />}
          {end && <Pin letter="B" spot={end} onDrop={(lon, lat) => onDrag("end", lon, lat, reach)} />}
        </Map>
      </div>
    </figure>
  );
}

const STATES = { works: "it works", police: "it is broken, police direct the cars", off: "it is broken" };

/** The traffic lights, bigger and with their names once you are close. They only change with the size,
    not with every picture of the film. */
const Lights = memo(function Lights({ lights, size }: { lights: Light[]; size: "small" | "medium" | "large" }) {
  return lights.map(({ name, lon, lat, state }) => (
    <Marker key={name} longitude={lon} latitude={lat} className="light">
      <span data-size={size} title={`Traffic light, ${name}: ${STATES[state]}`}>
        <LightIcon state={state} />
        {size === "large" && <small>{name}</small>}
      </span>
    </Marker>
  ));
});

/** A little traffic light. A broken one is dark and crossed out, so you do not need the colours to tell. */
export function LightIcon({ state }: { state: Light["state"] }) {
  const works = state === "works";
  return (
    <svg className="light-icon" data-works={works} viewBox="0 0 12 24" aria-hidden="true">
      <rect x="1" y="1" width="10" height="22" rx="4" />
      <circle cx="6" cy="6" r="2.3" />
      <circle cx="6" cy="12" r="2.3" />
      <circle cx="6" cy="18" r="2.3" />
      {!works && <path d="M1 21 11 3" />}
    </svg>
  );
}

/** One end of a new road. It follows the finger, then jumps to the junction it was dropped on. */
function Pin({ letter, spot, onDrop }: { letter: string; spot: Spot; onDrop: (lon: number, lat: number) => Promise<void> }) {
  const [held, setHeld] = useState<{ lng: number; lat: number } | null>(null);
  return (
    <Marker
      longitude={held?.lng ?? spot.lon}
      latitude={held?.lat ?? spot.lat}
      draggable
      onDrag={(e) => setHeld(e.lngLat)}
      onDragEnd={async (e) => {
        await onDrop(e.lngLat.lng, e.lngLat.lat);
        setHeld(null);
      }}
    >
      <i className="pin">{letter}</i>
    </Marker>
  );
}

function Counting({ counts: [flowing, slow, jammed, matatus] }: { counts: Film["counts"][number] }) {
  const n = (x: number) => x.toLocaleString("en");
  return (
    <>
      {n(flowing + slow + jammed)} cars · {n(jammed)} jammed
      {matatus > 0 && <span className="matatus"> · {n(matatus)} matatus</span>}
    </>
  );
}

function Road({ id, lines, paint }: { id: string; lines: Line[]; paint: object }) {
  // The same object as long as the road is the same: a new one makes the map draw all streets again
  const data = useMemo(() => ({ type: "MultiLineString" as const, coordinates: lines }), [lines]);
  return (
    <Source type="geojson" data={data}>
      <Layer id={id} type="line" layout={{ "line-join": "round" }} paint={paint} />
    </Source>
  );
}

/** Draws one picture of the film on the graphics card: a layer of dots for each kind. */
function Dots({ film, picture, zoom }: { film: Film | null; picture: number; zoom: number }) {
  const theme = useTheme();
  const overlay = useControl(() => new MapLibreOverlay({ interleaved: false }));
  const radius = Math.min(5, 1.5 * 1.35 ** Math.max(0, zoom - 11));
  let at = film?.begins[picture] ?? 0;
  const layers = theme.dots.map((colour, kind) => {
    const length = film?.counts[picture]?.[kind] ?? 0;
    const dots = film?.dots.subarray(at * 2, (at + length) * 2) ?? new Float32Array();
    at += length;
    return new ScatterplotLayer({
      id: `kind-${kind}`,
      data: { length, attributes: { getPosition: { value: dots, size: 2 } } },
      getFillColor: colour,
      getRadius: radius * SIZES[kind]!,
      radiusUnits: "pixels",
      stroked: kind === 3, // a rim keeps matatus apart from the cars around them
      getLineColor: theme.rim,
      getLineWidth: 1,
      lineWidthUnits: "pixels",
      updateTriggers: { getRadius: radius },
    });
  });
  overlay.setProps({ layers });
  return null;
}
