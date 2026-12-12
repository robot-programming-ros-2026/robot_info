# robot_info (ROS1 Noetic) - Purple Dodger controlled through ROS nodes

Robot Programming - final assignment (Part I + Part II). Package with the 4 ROS1 nodes of the game
and the launcher. Messages and services live in the package `robotinfo_msgs`.

## Team
| Name | GitHub | Main responsibility |
|------|--------|---------------------|
| _Member 1_ | @user1 | game_node, services, parameters |
| _Member 2_ | @user2 | info_user_node, control_node, result_game_node, launcher |
| _Member 3_ | @user3 | ROS2 package, ros1_bridge, rosbag, GitHub, documentation |

## Dependencies
Ubuntu 20.04 + ROS1 Noetic (desktop-full) + Python 3.

```bash
sudo apt update
sudo apt install xterm python3-pip
pip3 install pygame
```

## Build
```bash
mkdir -p ~/catkin_ws/src && cd ~/catkin_ws/src
git clone -b ROS https://github.com/robot-programming-ros-2026/robotinfo_msgs.git
git clone -b ROS https://github.com/robot-programming-ros-2026/robot_info.git
cd ~/catkin_ws
source /opt/ros/noetic/setup.bash
catkin_make
source devel/setup.bash
```
Make the scripts executable once: `chmod +x ~/catkin_ws/src/robot_info/scripts/*.py`.

## Run the complete game (recommended)
```bash
roslaunch robot_info robot_info.launch
```
An `xterm` window opens for `info_user_node` (answer name, username, age and difficulty), a small
**Control** window captures the arrow keys, and the game window opens. Click the Control window and
press an arrow key to leave the welcome screen.

## Run each node by hand (one terminal each, all with `source ~/catkin_ws/devel/setup.bash`)
```bash
roscore
rosrun robot_info game_node.py
rosrun robot_info control_node.py
rosrun robot_info result_game_node.py
rosrun robot_info info_user_node.py
```

## Nodes
| Node | Role |
|------|------|
| `info_user_node` | Asks name, username, age (validated) in the terminal, publishes `/user_information` and calls `/difficulty`. |
| `game_node` | Game logic in 3 phases (phase1 Welcome, phase2 Game, phase3 Final). Offers the services and holds the parameters. |
| `control_node` | Only keyboard input: publishes `RIGHT`, `LEFT`, `UP`, `DOWN` on `/keyboard_control`. |
| `result_game_node` | Subscribes to `/user_information` and `/result_information`, prints the final message and calls `/user_score` (service client). |

## Communication
| Kind | Name | Type | From -> To |
|------|------|------|-----------|
| topic | `/user_information` | `robotinfo_msgs/GameUserMsg` | info_user_node -> game_node, result_game_node |
| topic | `/keyboard_control` | `std_msgs/String` | control_node -> game_node (and robot_info2_node via ros1_bridge) |
| topic | `/result_information` | `std_msgs/Int64` | game_node -> result_game_node |
| service | `/user_score` | `robotinfo_msgs/GetUserScore` | result_game_node (client) -> game_node (server) |
| service | `/difficulty` | `robotinfo_msgs/SetGameDifficulty` | info_user_node (client) -> game_node (server) |

### Parameters (private to `/game_node`)
| Parameter | Type | Meaning |
|-----------|------|---------|
| `user_name` | string | username of the player (set when `/user_information` arrives) |
| `change_player_color` | int | 1 Red, 2 Purple, 3 Blue (change it live with `rosparam set /game_node/change_player_color 3`) |
| `screen_param` | string | current phase: `phase1`, `phase2`, `phase3` |

### Service examples
```bash
rosservice call /difficulty "change_difficulty: 'hard'"     # only works in phase1
rosservice call /user_score "username: 'ana_p'"             # percentage of the last score of that user (-1 if unknown)
```
Score percentage = `min(100, round(100 * final_score / 300))`.

## Game rules
Dodge the falling crates (+10 each) and collect coins (+20). A collision ends the game (phase3).
