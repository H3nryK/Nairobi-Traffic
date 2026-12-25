"""The `nairobi` command.

    nairobi run "Jogoo Road" --people 10000 --smart 50
    nairobi serve
"""
import argparse
import time

from .experiment import Answer, Question
from .roads import RoadMap


def run(args):
    question = Question(args.road, args.cars, args.people, args.smart, args.seed)
    began = time.perf_counter()
    try:
        answer = Answer(question, RoadMap()).summary()
    except ValueError as problem:
        raise SystemExit(str(problem))
    print(f"What if {args.road} closes? ({time.perf_counter() - began:.0f} seconds to work out)\n")
    print(f"{'':22s}{'Average minutes':>18s}{'Within an hour':>18s}{'Never arrived':>18s}")
    for key, label in (("everyone", "Everyone, per person"), ("car", "Car drivers"),
                       ("passenger", "Matatu passengers")):
        if answer[key]:
            a, b = answer[key]["normal"], answer[key]["closed"]
            print(f"{label:22s}" + "".join(f"{f'{x} -> {y}':>18s}" for x, y in (
                (minutes(a), minutes(b)), (f"{a['on_time']:.0%}", f"{b['on_time']:.0%}"),
                (f"{a['never']:,}", f"{b['never']:,}"))))
    print(f"\n{answer['rerouted']:,} vehicles had to find another way.")
    if answer["matatu"]:
        wait = answer["wait"]
        print(f"{answer['matatu']['count']} matatus ran. The closure cuts off {answer['stops_missed']:.0%} of their stops, "
              f"and the wait at the stage goes from {minutes(wait['normal'])} to {minutes(wait['closed'])} minutes.")
    a, b = answer["everyone"]["normal"]["on_time"], answer["everyone"]["closed"]["on_time"]
    if abs(a - b) < answer["chance"]:
        print("The difference is so small that it can be chance. Try a few seeds: --seed 2, --seed 3...")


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

    ask = commands.add_parser("run", help="close a road and compare", formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    usual = Question()
    ask.add_argument("road", nargs="?", default=usual.road, help="the road to close")
    ask.add_argument("--cars", type=int, default=usual.cars, help="how many cars")
    ask.add_argument("--people", type=int, default=usual.people, help="how many matatu passengers, 0 for no matatus")
    ask.add_argument("--smart", type=int, default=usual.smart, help="%% of car drivers who avoid jams")
    ask.add_argument("--seed", type=int, default=usual.seed, help="another number gives other random trips")
    ask.set_defaults(do=run)

    web = commands.add_parser("serve", help="open the live map in your browser")
    web.add_argument("--port", type=int, default=8000)
    web.set_defaults(do=serve)

    commands.add_parser("get-map", help="download the road map (about 2 minutes)").set_defaults(do=get_map)
    commands.add_parser("get-matatus", help="download the matatu lines (after get-map)").set_defaults(do=get_matatus)

    args = parser.parse_args()
    args.do(args)


if __name__ == "__main__":
    main()
