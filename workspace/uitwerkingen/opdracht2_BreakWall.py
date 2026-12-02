#!/usr/bin/env python3
"""
Pick & place: de muur uit opdracht2_BuildWall.py afbreken en de stenen terugleggen
op hun oorspronkelijke plek in het 5 x 5 voorraadraster.

De stenen worden in omgekeerde bouwvolgorde van de muur gepakt (laatst geplaatst eerst,
dus van boven naar beneden). Steen k van de muur gaat terug naar rasterpositie k,
waar hij tijdens het bouwen vandaan kwam. Alle parameters komen uit opdracht2_BuildWall.py.
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # allow running this file directly

import config
from opdracht2_BuildWall import (
    APPROACH_HEIGHT,
    MAX_BRICKS,
    SAFE_Z,
    SPEED_FAST,
    SPEED_SLOW,
    WALL_BASE_COUNT,
    Pose,
    Robot,
    grid_pick_poses,
    wall_brick_count,
    wall_place_poses,
)


def pick_from_wall(robot: Robot, p: Pose):
    robot.move_to(Pose(p.x, p.y, SAFE_Z), SPEED_FAST)
    robot.gripper_open()
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_FAST)
    robot.move_to(p, SPEED_SLOW)
    robot.gripper_close()
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_SLOW)
    robot.move_to(Pose(p.x, p.y, SAFE_Z), SPEED_FAST)


def place_in_grid(robot: Robot, p: Pose):
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_FAST)
    robot.move_to(p, SPEED_SLOW)
    robot.gripper_open()
    robot.move_to(p.above(APPROACH_HEIGHT), SPEED_SLOW)


def break_wall(robot: Robot, base_count: int = WALL_BASE_COUNT):
    needed = wall_brick_count(base_count)
    if needed > MAX_BRICKS:
        raise ValueError(f"Muur met basis {base_count} vraagt {needed} stenen, "
                         f"maar het raster heeft er maar {MAX_BRICKS}.")

    # Steen k van de muur kwam uit rasterpositie k
    wall = list(wall_place_poses(base_count))
    grid = list(grid_pick_poses())[:needed]

    robot.home()
    for k in reversed(range(needed)):
        layer, idx, src = wall[k]
        dst = grid[k]
        print(f"Laag {layer + 1}, steen {idx + 1}: pak van {src}, leg terug op {dst}")
        pick_from_wall(robot, src)
        robot.move_to(Pose(dst.x, dst.y, SAFE_Z), SPEED_FAST)
        place_in_grid(robot, dst)
        robot.move_to(Pose(dst.x, dst.y, SAFE_Z), SPEED_FAST)

    robot.home()
    print(f"Klaar: {needed} stenen teruggelegd in het raster.")


if __name__ == "__main__":
    robot = Robot(config.ROBOT_IP)
    try:
        robot.connect()
        break_wall(robot)
    finally:
        robot.disconnect()
