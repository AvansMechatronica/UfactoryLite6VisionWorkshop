#!/usr/bin/env python3
"""
Bouwt de muur uit opdracht2_BuildWall.py op en breekt hem weer af (opdracht2_BreakWall.py),
continu in een loop. Stop met Ctrl+C; de robot maakt de lopende beweging af, de gripper
gaat uit en de verbinding wordt gesloten.

Voorwaarde: begin met alle stenen op hun plek in het voorraadraster.
Na Ctrl+C midden in een cyclus staat de muur mogelijk half; breek of bouw hem dan handmatig af.
"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # allow running this file directly

import config
from opdracht2_BreakWall import break_wall
from opdracht2_BuildWall import Robot, WALL_BASE_COUNT, build_wall

MAX_CYCLES = None  # None = oneindig; of een aantal cycli


def main():
    robot = Robot(config.ROBOT_IP)
    try:
        robot.connect()
        cycle = 0
        while MAX_CYCLES is None or cycle < MAX_CYCLES:
            cycle += 1
            print(f"=== Cyclus {cycle}: bouwen ===")
            build_wall(robot, WALL_BASE_COUNT)
            print(f"=== Cyclus {cycle}: afbreken ===")
            break_wall(robot, WALL_BASE_COUNT)
    except KeyboardInterrupt:
        print("Gestopt door gebruiker")
    finally:
        robot.disconnect()


if __name__ == "__main__":
    main()
