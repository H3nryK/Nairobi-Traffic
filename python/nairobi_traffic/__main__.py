"""The `nairobi` command.

    nairobi close "Jogoo Road"
    nairobi widen "Jogoo Road" --lanes 2
    nairobi build Umoja Town
    nairobi lights
    nairobi serve
"""
import argparse
import time

from .experiment import Mornings, Question
from .places import find_place
from .roads import RoadMap


def close(args):
    ask(args, road=args.road)


def widen(args):
    ask(args, road=args.road, lanes=args.lanes, what="widen")


def lights(args):
    ask(args, road="", what="lights")


def build(args):
    roads = RoadMap()
    ends = []
    for text in (args.start, args.end):
        try:
            junction = roads.junction_at(*find_place(text))
        except ValueError as problem:
            raise SystemExit(str(problem))
        if junction is None:
            raise SystemExit(f"There is no road within 500 metres of {text}")
        ends.append((float(roads.x[junction]), float(roads.y[junction])))
    ask(args, roads, road="", start=ends[0], end=ends[1], lanes=args.lanes, what="build")


def ask(args, roads=None, **what):
    question = Question(cars=args.cars, people=args.people, smart=args.smart, seed=args.seed, **what)
    began = time.perf_counter()
    try:
        found = Mornings(question, roads or RoadMap())
    except ValueError as problem:
        raise SystemExit(str(problem))
    print(found.change.title)
    for i, _ in enumerate(found.run(args.mornings), 1):
        print(f"\r{i} of {args.mornings} mornings done, {time.perf_counter() - began:.0f} seconds", end="", flush=True)
    answer = found.summary()
    print("\n")
    print(f"{'Before -> after':22s}{'Average minutes':>18s}{'Within an hour':>18s}{'Never arrived':>18s}")
    for key, label in (("everyone", "Everyone, per person"), ("car", "Car drivers"),
                       ("passenger", "Matatu passengers")):
        if answer[key]:
            a, b = answer[key]["normal"], answer[key]["changed"]
            print(f"{label:22s}" + "".join(f"{f'{x} -> {y}':>18s}" for x, y in (
                (minutes(a), minutes(b)), (f"{a['on_time']:.1%}", f"{b['on_time']:.1%}"),
                (f"{a['never']:,.0f}", f"{b['never']:,.0f}"))))
    more = answer["gain"]
    print(f"\n{abs(more):,} {'more' if more > 0 else 'fewer'} people arrive within an hour." if more else
          "\nNo clear effect: the differences are so small that they can be luck.")
    if args.mornings > 1:
        print("Morning by morning:", ", ".join(f"{x:+,}" for x in answer["each"]))
    where = "came past these lights" if question.what == "lights" else "drove on this road"
    print(f"Vehicles that {where}: {answer['used']['normal']:,.0f} -> {answer['used']['changed']:,.0f}")
    if answer["matatu"]:
        wait = answer["wait"]
        print(f"Wait for a matatu: {minutes(wait['normal'])} -> {minutes(wait['changed'])} minutes ({answer['matatu']['count']:.0f} matatus)")
    if answer["stops_missed"]:
        print(f"Matatu stops cut off: {answer['stops_missed']:.0%}")


def minutes(day):
    return "-" if day["minutes"] is None else f"{day['minutes']:.1f}"


def serve(args):
    from .server import start
    start(args.port)


def get_map(args):
    from .download import roads
    roads.main()


def get_matatus(args):
    from .download import matatus
    matatus.main()


def main():
    parser = argparse.ArgumentParser(prog="nairobi", description='"What if" questions about Nairobi traffic')
    commands = parser.add_subparsers(required=True, metavar="command")

    usual = Question()
    trips = argparse.ArgumentParser(add_help=False)
    trips.add_argument("--cars", type=int, default=usual.cars, help="how many cars")
    trips.add_argument("--people", type=int, default=usual.people, help="how many matatu passengers, 0 for no matatus")
    trips.add_argument("--smart", type=int, default=usual.smart, help="%% of car drivers who avoid jams")
    trips.add_argument("--seed", type=int, default=usual.seed, help="another number gives other random trips")
    trips.add_argument("--mornings", type=int, choices=range(1, 11), default=5, metavar="1-10",
                       help="how many mornings to take the average of")

    def question(name, work, help, **more):
        command = commands.add_parser(name, help=help, parents=[trips],
                                      formatter_class=argparse.ArgumentDefaultsHelpFormatter, **more)
        command.set_defaults(do=work)
        return command

    question("close", close, "what if a road closes?", aliases=["run"]).add_argument(
        "road", nargs="?", default=usual.road, help="the road to close")
    more = question("widen", widen, "what if a road gets more lanes?")
    more.add_argument("road", help="the road to widen")
    more.add_argument("--lanes", type=int, choices=range(1, 5), default=1, help="extra lanes in each direction")
    new = question("build", build, "what if there is a new road?")
    new.add_argument("start", help="Town, an estate such as Umoja, or longitude,latitude")
    new.add_argument("end", help="the same")
    new.add_argument("--lanes", type=int, choices=range(1, 5), default=2, help="lanes in each direction")

    question("lights", lights, "what if every broken traffic light worked?")

    web = commands.add_parser("serve", help="open the live map in your browser")
    web.add_argument("--port", type=int, default=8000)
    web.set_defaults(do=serve)

    commands.add_parser("get-map", help="download the road map (about 2 minutes)").set_defaults(do=get_map)
    commands.add_parser("get-matatus", help="download the matatu lines (after get-map)").set_defaults(do=get_matatus)

    args = parser.parse_args()
    args.do(args)


if __name__ == "__main__":
    main()
