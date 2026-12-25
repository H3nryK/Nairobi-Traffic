import { ScatterplotLayer } from "@deck.gl/layers";
import { MapLibreOverlay } from "@deck.gl/maplibre";
import { setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { type Ref, useMemo } from "react";
import { Layer, Map, type MapRef, Source, useControl, type ViewState } from "react-map-gl/maplibre";
import type { Film, Line } from "./api";
import { useMedia, useTheme } from "./theme";

setWorkerUrl(workerUrl);

export type View = Pick<ViewState, "longitude" | "latitude" | "zoom">;

const SIZES = [1, 1.15, 1.3, 1.9]; // flowing, slow, jammed, matatu: what matters most is biggest

type Props = {
  title: string;
  view: View;
  onView: (view: View) => void;
  onPick: (lon: number, lat: number, within: number) => void;
  /** The road that is chosen in the form */
  chosen: Line[];
  /** The road that the film is about */
  road: Line[];
  closed: boolean;
  film: Film | null;
  picture: number;
  ref?: Ref<MapRef>;
};

export function TrafficMap({ title, view, onView, onPick, chosen, road, closed, film, picture, ref }: Props) {
  const theme = useTheme();
  const touch = useMedia("(pointer: coarse)");
  const counts = film?.counts[picture];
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
          onClick={(e) => {
            const metresPerPixel = 78_271 / 2 ** view.zoom; // near the equator
            onPick(e.lngLat.lng, e.lngLat.lat, (touch ? 16 : 8) * metresPerPixel); // fingers are less exact
          }}
        >
          <Road id="chosen" lines={chosen} paint={{ "line-color": theme.ink, "line-width": 11, "line-opacity": 0.22 }} />
          <Road
            id={closed ? "closed" : "open"} // a dash pattern cannot be switched off, so these are two layers
            lines={road}
            paint={{ "line-color": theme.ink, "line-width": 2.5, ...(closed && { "line-dasharray": [2, 1.4] }) }}
          />
          <Dots film={film} picture={picture} zoom={view.zoom} />
        </Map>
      </div>
    </figure>
  );
}

function Counting({ counts: [flowing, slow, jammed, matatus] }: { counts: Film["counts"][number] }) {
  const n = (x: number) => x.toLocaleString("en");
  return (
    <>
      {n(flowing + slow + jammed)} cars · {n(jammed)} jammed{matatus > 0 && ` · ${n(matatus)} matatus`}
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
