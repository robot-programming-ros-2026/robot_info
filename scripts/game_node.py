#!/usr/bin/env python3
"""game_node: Purple Dodger adapted to ROS1.

Phases: phase1 Welcome -> phase2 Game -> phase3 Final.
Subscribes : /user_information (GameUserMsg), /keyboard_control (String)
             commands: RIGHT LEFT UP DOWN (RESTART: developer shortcut, phase3 -> phase1)
Publishes  : /result_information (Int64)
Services   : /user_score (GetUserScore), /difficulty (SetGameDifficulty)
Parameters : ~user_name, ~change_player_color, ~screen_param
"""
import math
import queue
import random

import pygame
import rospy
from std_msgs.msg import Int64, String

from robotinfo_msgs.msg import GameUserMsg
from robotinfo_msgs.srv import (GetUserScore, GetUserScoreResponse,
                                SetGameDifficulty, SetGameDifficultyResponse)


class GameNode(object):
    # ------------------------------------------------------------------
    # Constants (read-only, not game state)
    # ------------------------------------------------------------------
    WIDTH = 800
    HEIGHT = 600
    FPS = 60

    PHASE_WELCOME = 'phase1'
    PHASE_GAME = 'phase2'
    PHASE_FINAL = 'phase3'

    INK = (28, 20, 18)
    WHITE = (255, 255, 255)
    CREAM = (248, 236, 205)
    PAPER = (238, 220, 176)
    PAPER_DARK = (224, 201, 150)
    SEPIA = (120, 90, 60)
    PURPLE = (160, 60, 220)
    PURPLE_DARK = (108, 36, 160)
    PURPLE_LIGHT = (200, 130, 245)
    RED = (218, 52, 46)
    RED_DARK = (150, 28, 30)
    YELLOW = (252, 204, 64)
    GOLD = (196, 134, 24)

    # change_player_color parameter: value -> (name, main, dark, light)
    PLAYER_COLORS = {
        1: ('Red', (218, 52, 46), (150, 28, 30), (240, 130, 120)),
        2: ('Purple', (160, 60, 220), (108, 36, 160), (200, 130, 245)),
        3: ('Blue', (60, 120, 230), (30, 70, 160), (140, 190, 250)),
    }

    # difficulty -> (initial obstacle speed, initial spawn delay in ms)
    DIFFICULTIES = {
        'easy': (3.0, 1100),
        'medium': (4.0, 900),
        'hard': (5.5, 650),
    }

    PLAYER_SIZE = 50
    PLAYER_STEP = 14          # pixels per received movement command
    MIN_OBSTACLE_WIDTH = 40
    MAX_OBSTACLE_WIDTH = 110
    OBSTACLE_HEIGHT = 30
    # Sides the obstacles come from (add 'BOTTOM' to make it harder): 50 % from
    # above and 25 % from each side.
    SPAWN_SIDES = ('TOP', 'TOP', 'LEFT', 'RIGHT')
    SIDE_REACTION = 220       # px: near an edge, side obstacles avoid the player's lane
    COIN_SIZE = 24
    COIN_SPEED = 3
    COIN_POINTS = 20
    COIN_DELAY = 3500
    REFERENCE_SCORE = 300     # score that counts as 100 % in /user_score

    FONT_NAMES = 'impact,arialblack,georgia,timesnewroman'

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------
    def __init__(self):
        rospy.init_node('game_node')

        # --- pygame ---
        pygame.init()
        self._screen = pygame.display.set_mode((self.WIDTH, self.HEIGHT))
        pygame.display.set_caption('Purple Dodger')
        self._clock = pygame.time.Clock()
        self._title_font = pygame.font.SysFont(self.FONT_NAMES, 84)
        self._font = pygame.font.SysFont(self.FONT_NAMES, 38)
        self._small_font = pygame.font.SysFont(self.FONT_NAMES, 26)
        self._text_cache = {}
        self._vignette = self._make_vignette()
        self._grain_frames = self._make_grain_frames()

        # --- game state (everything lives inside the object) ---
        self._phase = self.PHASE_WELCOME
        self._user = None                 # GameUserMsg received
        self._difficulty = 'medium'
        self._scores = {}                 # username -> score percentage
        self._high_score = 0
        self._final_percent = 0
        self._commands = queue.Queue()    # movement commands from callbacks
        self._running = True
        self._t = 0
        self._delta = 0
        self._color_timer = 0
        self._player_color = 2
        self._player = pygame.Rect(0, 0, self.PLAYER_SIZE, self.PLAYER_SIZE)
        self._reset_game()

        # --- ROS parameters (private: /game_node/...) ---
        rospy.set_param('~user_name', '')
        rospy.set_param('~screen_param', self.PHASE_WELCOME)
        self._player_color = self._read_player_color()
        rospy.set_param('~change_player_color', self._player_color)

        # --- ROS interfaces ---
        self._pub_result = rospy.Publisher('/result_information', Int64,
                                           queue_size=10, latch=True)
        self._sub_user = rospy.Subscriber('/user_information', GameUserMsg,
                                          self.user_callback, queue_size=10)
        self._sub_keys = rospy.Subscriber('/keyboard_control', String,
                                          self.keyboard_callback, queue_size=50)
        self._srv_score = rospy.Service('/user_score', GetUserScore,
                                        self.handle_user_score)
        self._srv_difficulty = rospy.Service('/difficulty', SetGameDifficulty,
                                             self.handle_difficulty)
        rospy.loginfo('Welcome phase started.')

    # ------------------------------------------------------------------
    # ROS callbacks / services (run in other threads: only touch simple state)
    # ------------------------------------------------------------------
    def user_callback(self, msg):
        self._user = msg
        rospy.set_param('~user_name', msg.username)
        rospy.loginfo('Welcome, %s! (username: %s, age: %d)',
                      msg.name, msg.username, msg.age)

    def keyboard_callback(self, msg):
        self._commands.put(msg.data)

    def handle_user_score(self, request):
        score = self._scores.get(request.username, -1)
        rospy.loginfo('/user_score request for "%s" -> %d',
                      request.username, score)
        return GetUserScoreResponse(score=score)

    def handle_difficulty(self, request):
        level = request.change_difficulty.strip().lower()
        if self._phase != self.PHASE_WELCOME:
            rospy.logwarn('Difficulty can only be changed in phase1.')
            return SetGameDifficultyResponse(success=False)
        if level not in self.DIFFICULTIES:
            rospy.logwarn('Unknown difficulty "%s".', request.change_difficulty)
            return SetGameDifficultyResponse(success=False)
        self._difficulty = level
        rospy.loginfo('Difficulty changed to "%s".', level)
        return SetGameDifficultyResponse(success=True)

    # ------------------------------------------------------------------
    # Game logic helpers
    # ------------------------------------------------------------------
    def _read_player_color(self):
        value = rospy.get_param('~change_player_color', self._player_color)
        if value in self.PLAYER_COLORS:
            return value
        rospy.logwarn('change_player_color must be 1, 2 or 3 (got %s).', value)
        return self._player_color

    def _reset_game(self):
        speed, delay = self.DIFFICULTIES[self._difficulty]
        self._player.x = self.WIDTH // 2 - self.PLAYER_SIZE // 2
        self._player.y = self.HEIGHT - 80
        self._obstacles = []
        self._obstacle_speed = speed
        self._spawn_delay = delay
        self._spawn_timer = 0
        self._coins = []
        self._coin_timer = 0
        self._score = 0
        self._level = 1
        self._facing = (0, 0)     # direction the player looks at (dx, dy)

    def _make_obstacle(self, rect, dx, dy):
        """An obstacle moves (dx, dy) * speed pixels per frame."""
        return {'rect': rect, 'x': float(rect.x), 'y': float(rect.y),
                'dx': dx, 'dy': dy}

    def _side_lane(self, side):
        """Y of a lane for an obstacle coming from 'LEFT' or 'RIGHT'. If the
        player is close to that edge its lane is avoided, so it can react."""
        y = random.randint(0, self.HEIGHT - self.OBSTACLE_HEIGHT)
        gap = self._player.left if side == 'LEFT' else self.WIDTH - self._player.right
        margin = self.PLAYER_SIZE + self.OBSTACLE_HEIGHT
        if gap >= self.SIDE_REACTION or abs(y - self._player.y) >= margin:
            return y
        free = [(low, high) for low, high in
                ((0, self._player.y - margin),
                 (self._player.y + margin, self.HEIGHT - self.OBSTACLE_HEIGHT))
                if high >= low]
        if not free:
            return None
        low, high = random.choice(free)
        return random.randint(low, high)

    def _create_obstacle(self):
        width = random.randint(self.MIN_OBSTACLE_WIDTH, self.MAX_OBSTACLE_WIDTH)
        height = self.OBSTACLE_HEIGHT
        side = random.choice(self.SPAWN_SIDES)
        if side in ('LEFT', 'RIGHT'):
            y = self._side_lane(side)
            if y is not None:
                if side == 'LEFT':
                    self._obstacles.append(self._make_obstacle(
                        pygame.Rect(-width, y, width, height), 1, 0))
                else:
                    self._obstacles.append(self._make_obstacle(
                        pygame.Rect(self.WIDTH, y, width, height), -1, 0))
                return
            side = 'TOP'              # no free lane: fall from above instead
        x = random.randint(0, self.WIDTH - width)
        if side == 'BOTTOM':
            self._obstacles.append(self._make_obstacle(
                pygame.Rect(x, self.HEIGHT, width, height), 0, -1))
        else:
            self._obstacles.append(self._make_obstacle(
                pygame.Rect(x, -height, width, height), 0, 1))

    def _is_gone(self, obstacle):
        """True when the obstacle has crossed the whole screen."""
        rect = obstacle['rect']
        if obstacle['dy'] > 0:
            return rect.top > self.HEIGHT
        if obstacle['dy'] < 0:
            return rect.bottom < 0
        return rect.left > self.WIDTH if obstacle['dx'] > 0 else rect.right < 0

    def _create_coin(self):
        x = random.randint(0, self.WIDTH - self.COIN_SIZE)
        self._coins.append(pygame.Rect(x, -self.COIN_SIZE,
                                       self.COIN_SIZE, self.COIN_SIZE))

    def _update_difficulty(self):
        new_level = self._score // 50 + 1
        while self._level < new_level:
            self._level += 1
            self._obstacle_speed += 0.5
            if self._spawn_delay > 300:
                self._spawn_delay -= 50

    def _drain_commands(self):
        """Returns the movement commands received since the last frame."""
        commands = []
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return commands
            if command in ('RIGHT', 'LEFT', 'UP', 'DOWN', 'RESTART'):
                commands.append(command)
            else:
                rospy.logwarn('Unknown command ignored: %s', command)

    def _change_phase(self, phase):
        self._phase = phase
        rospy.set_param('~screen_param', phase)
        if phase == self.PHASE_WELCOME:
            rospy.loginfo('Welcome phase started.')
        elif phase == self.PHASE_GAME:
            rospy.loginfo('Game phase started.')
        elif phase == self.PHASE_FINAL:
            rospy.loginfo('Final phase reached, calculating score.')

    # ------------------------------------------------------------------
    # The three phases (one method each)
    # ------------------------------------------------------------------
    def welcome_phase(self):
        """Phase 1: greet the player and wait for the first arrow command."""
        moves = [c for c in self._drain_commands() if c != 'RESTART']
        if self._user is not None and moves:
            self._reset_game()
            self._change_phase(self.PHASE_GAME)
            return

        t = self._t
        self._draw_background(t)
        bob = int(math.sin(t * 0.004) * 6)
        self._draw_player(pygame.Rect(110, 395 + bob, 50, 50), (1, 0))
        self._draw_obstacle(pygame.Rect(630, 400 - bob, 90, 30))

        self._draw_outlined_text(
            'PURPLE DODGER', self._title_font, self.PURPLE,
            (self.WIDTH // 2, 150 + int(math.sin(t * 0.003) * 5)),
            thickness=5, shadow=6)
        pygame.draw.line(self._screen, self.INK, (150, 228), (650, 228), 4)
        pygame.draw.circle(self._screen, self.RED, (self.WIDTH // 2, 228), 9)
        pygame.draw.circle(self._screen, self.INK, (self.WIDTH // 2, 228), 9, 3)

        self._draw_card((self.WIDTH // 2 - 290, 256, 580, 112), self.CREAM)
        label = self._font.render('Avoid the falling obstacles!', True, self.INK)
        self._blit_fit(label, (self.WIDTH // 2, 290), 550)
        label = self._small_font.render('Move with the ARROW KEYS (Control window)',
                                        True, self.SEPIA)
        self._blit_fit(label, (self.WIDTH // 2, 338), 550)

        if self._user is None:
            greeting = 'Waiting for player data...'
            hint = 'Fill in the registration terminal'
        else:
            shown = self._user.name
            if len(shown) > 24:
                shown = shown[:23] + '...'
            greeting = 'Hello, {}!'.format(shown)
            hint = 'Press an arrow key to start'
        self._draw_outlined_text(
            greeting, self._font, self.YELLOW,
            (self.WIDTH // 2, 415 + int(math.sin(t * 0.008) * 3)),
            thickness=3, shadow=3)
        label = self._small_font.render(hint, True, self.INK)
        self._blit_fit(label, (self.WIDTH // 2, 465), 700)

        self._draw_text_card(
            'Difficulty: {}   |   High Score: {}'.format(
                self._difficulty.upper(), self._high_score),
            self._small_font, self.CREAM, self.RED,
            center=(self.WIDTH // 2, 525))
        self._draw_film_overlay(t)

    def game_phase(self):
        """Phase 2: move the player with the received commands and play."""
        # Player color: read from the parameter server twice per second only.
        self._color_timer += self._delta
        if self._color_timer >= 500:
            self._color_timer = 0
            self._player_color = self._read_player_color()

        dx = dy = 0
        for command in self._drain_commands():
            if command == 'RIGHT':
                self._player.x += self.PLAYER_STEP
                dx += 1
            elif command == 'LEFT':
                self._player.x -= self.PLAYER_STEP
                dx -= 1
            elif command == 'UP':
                self._player.y -= self.PLAYER_STEP
                dy -= 1
            elif command == 'DOWN':
                self._player.y += self.PLAYER_STEP
                dy += 1
        if dx or dy:                  # the player looks where it moves
            self._facing = ((dx > 0) - (dx < 0), (dy > 0) - (dy < 0))
        self._player.clamp_ip(self._screen.get_rect())

        self._spawn_timer += self._delta
        if self._spawn_timer >= self._spawn_delay:
            self._spawn_timer = 0
            self._create_obstacle()

        self._coin_timer += self._delta
        if self._coin_timer >= self.COIN_DELAY:
            self._coin_timer = 0
            self._create_coin()

        for coin in self._coins[:]:
            coin.y += self.COIN_SPEED
            if coin.top > self.HEIGHT:
                self._coins.remove(coin)
            elif self._player.colliderect(coin):
                self._coins.remove(coin)
                self._score += self.COIN_POINTS
                self._update_difficulty()

        crashed = False
        for obstacle in self._obstacles[:]:
            obstacle['x'] += obstacle['dx'] * self._obstacle_speed
            obstacle['y'] += obstacle['dy'] * self._obstacle_speed
            obstacle['rect'].x = int(obstacle['x'])
            obstacle['rect'].y = int(obstacle['y'])
            if self._is_gone(obstacle):
                self._obstacles.remove(obstacle)
                self._score += 10
                self._update_difficulty()
            elif self._player.colliderect(obstacle['rect']):
                crashed = True

        # drawing
        t = self._t
        self._draw_background(t)
        for obstacle in self._obstacles:
            self._draw_obstacle(obstacle['rect'], (obstacle['dx'], obstacle['dy']))
        for coin in self._coins:
            self._draw_coin(coin, t)
        self._draw_player(self._player, self._facing)
        self._draw_text_card('Score: {}'.format(self._score), self._font,
                             self.INK, self.CREAM, topleft=(20, 16))
        self._draw_film_overlay(t)

        if crashed:
            self._finish_game()

    def _finish_game(self):
        """Transition to phase 3: compute + store + publish the final score."""
        self._change_phase(self.PHASE_FINAL)
        username = self._user.username
        self._high_score = max(self._high_score, self._score)
        self._final_percent = min(
            100, int(round(100.0 * self._score / self.REFERENCE_SCORE)))
        # Store BEFORE publishing so /user_score already answers correctly
        # when result_game_node reacts to /result_information.
        self._scores[username] = self._final_percent
        self._pub_result.publish(Int64(data=self._score))
        rospy.loginfo('Final score of %s: %d points (%d %%) published on '
                      '/result_information.', username, self._score,
                      self._final_percent)

    def final_phase(self):
        """Phase 3: show the result. RESTART goes back to phase1 (same player)."""
        if 'RESTART' in self._drain_commands():
            self._reset_game()
            self._change_phase(self.PHASE_WELCOME)
            return
        t = self._t
        sw, w = self._screen, self.WIDTH
        self._draw_background(t)
        pygame.draw.rect(sw, self.INK, (0, 122, w, 116))
        pygame.draw.rect(sw, self.RED, (0, 130, w, 100))
        pygame.draw.line(sw, self.CREAM, (0, 138), (w, 138), 3)
        pygame.draw.line(sw, self.CREAM, (0, 222), (w, 222), 3)
        self._draw_outlined_text(
            'GAME OVER', self._title_font, self.CREAM,
            (w // 2, 180 + int(math.sin(t * 0.005) * 3)), thickness=5, shadow=5)
        self._draw_text_card('Final Score: {}'.format(self._score), self._font,
                             self.INK, self.CREAM, center=(w // 2, 295))
        self._draw_text_card(
            '{}  -  {} %'.format(self._user.username, self._final_percent),
            self._small_font, self.CREAM, self.PURPLE, center=(w // 2, 355))
        self._draw_text_card('High Score: {}'.format(self._high_score),
                             self._small_font, self.CREAM, self.SEPIA,
                             center=(w // 2, 405))
        self._draw_outlined_text('Result published', self._font, self.YELLOW,
                                 (w // 2, 465 + int(math.sin(t * 0.008) * 3)),
                                 thickness=3, shadow=3)
        label = self._small_font.render('Close this window to exit', True, self.INK)
        self._blit_fit(label, (w // 2, 515), 700)
        self._draw_film_overlay(t)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def main(self):
        while not rospy.is_shutdown() and self._running:
            self._delta = self._clock.tick(self.FPS)
            self._t = pygame.time.get_ticks()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:      # window closed
                    self._running = False
            if self._phase == self.PHASE_WELCOME:
                self.welcome_phase()
            elif self._phase == self.PHASE_GAME:
                self.game_phase()
            else:
                self.final_phase()
            pygame.display.flip()
        pygame.quit()

    # ------------------------------------------------------------------
    # Drawing (your original functions, now methods: no globals)
    # ------------------------------------------------------------------
    def _fit(self, surf, max_width):
        """Scales a rendered text down when it is wider than max_width.
        (Fonts differ between systems, the default one can be much wider.)"""
        if surf.get_width() <= max_width:
            return surf
        ratio = max_width / float(surf.get_width())
        return pygame.transform.smoothscale(
            surf, (int(max_width), max(1, int(surf.get_height() * ratio))))

    def _blit_fit(self, surf, center, max_width):
        surf = self._fit(surf, max_width)
        self._screen.blit(surf, surf.get_rect(center=center))

    def _make_outlined_text(self, text, text_font, color, outline, thickness, shadow):
        base = text_font.render(text, True, color)
        edge = text_font.render(text, True, outline)
        surf = pygame.Surface(
            (base.get_width() + thickness * 2 + shadow,
             base.get_height() + thickness * 2 + shadow), pygame.SRCALPHA)
        for dx in range(-thickness, thickness + 1):
            for dy in range(-thickness, thickness + 1):
                if dx * dx + dy * dy <= thickness * thickness + 1:
                    if shadow:
                        surf.blit(edge, (thickness + dx + shadow,
                                         thickness + dy + shadow))
                    surf.blit(edge, (thickness + dx, thickness + dy))
        surf.blit(base, (thickness, thickness))
        return surf

    def _draw_outlined_text(self, text, text_font, color, center,
                            outline=None, thickness=3, shadow=0):
        outline = self.INK if outline is None else outline
        key = (text, id(text_font), color, outline, thickness, shadow)
        if key not in self._text_cache:
            self._text_cache[key] = self._fit(self._make_outlined_text(
                text, text_font, color, outline, thickness, shadow), self.WIDTH - 60)
        surf = self._text_cache[key]
        self._screen.blit(surf, surf.get_rect(center=center))

    def _draw_card(self, rect, fill=None, shadow=5):
        fill = self.CREAM if fill is None else fill
        rect = pygame.Rect(rect)
        pygame.draw.rect(self._screen, self.INK, rect.move(shadow, shadow),
                         border_radius=10)
        pygame.draw.rect(self._screen, self.INK, rect, border_radius=10)
        pygame.draw.rect(self._screen, fill, rect.inflate(-8, -8), border_radius=7)

    def _draw_text_card(self, text, text_font, text_color, fill,
                        center=None, topleft=None, topright=None):
        label = self._fit(text_font.render(text, True, text_color), self.WIDTH - 90)
        rect = pygame.Rect(0, 0, label.get_width() + 30, label.get_height() + 14)
        if center is not None:
            rect.center = center
        elif topleft is not None:
            rect.topleft = topleft
        else:
            rect.topright = topright
        self._draw_card(rect, fill, shadow=4)
        self._screen.blit(label, label.get_rect(center=rect.center))
        return rect

    def _make_vignette(self):
        small = pygame.Surface((40, 30), pygame.SRCALPHA)
        for x in range(40):
            for y in range(30):
                dx = (x - 19.5) / 19.5
                dy = (y - 14.5) / 14.5
                dist = math.sqrt(dx * dx + dy * dy)
                amount = min(1.0, max(0.0, (dist - 0.6) / 0.8))
                small.set_at((x, y), (45, 25, 8, int(170 * amount ** 1.5)))
        return pygame.transform.smoothscale(small, (self.WIDTH, self.HEIGHT))

    def _make_grain_frames(self, count=4):
        frames = []
        for _ in range(count):
            grain = pygame.Surface((self.WIDTH, self.HEIGHT), pygame.SRCALPHA)
            for _ in range(1400):
                x = random.randint(0, self.WIDTH - 1)
                y = random.randint(0, self.HEIGHT - 1)
                shade = random.choice([(0, 0, 0), (255, 255, 255)])
                size = random.randint(1, 2)
                grain.fill((*shade, random.randint(25, 70)), (x, y, size, size))
            frames.append(grain)
        return frames

    def _draw_background(self, t):
        self._screen.fill(self.PAPER)
        cx, cy = self.WIDTH // 2, self.HEIGHT // 2
        rays = 18
        step = 2 * math.pi / rays
        offset = t * 0.00006
        radius = 1000
        for i in range(rays):
            a1 = offset + i * step
            a2 = a1 + step / 2
            points = [(cx, cy),
                      (cx + radius * math.cos(a1), cy + radius * math.sin(a1)),
                      (cx + radius * math.cos(a2), cy + radius * math.sin(a2))]
            pygame.draw.polygon(self._screen, self.PAPER_DARK, points)

    def _draw_film_overlay(self, t):
        self._screen.blit(self._vignette, (0, 0))
        self._screen.blit(self._grain_frames[(t // 70) % len(self._grain_frames)],
                          (0, 0))
        if random.random() < 0.25:
            x = random.randint(10, self.WIDTH - 10)
            y = random.randint(0, self.HEIGHT - 200)
            pygame.draw.line(self._screen, (70, 52, 36), (x, y),
                             (x + random.randint(-2, 2), y + random.randint(40, 160)), 1)
        pygame.draw.rect(self._screen, self.INK, (0, 0, self.WIDTH, self.HEIGHT), 8)
        pygame.draw.rect(self._screen, self.CREAM,
                         (8, 8, self.WIDTH - 16, self.HEIGHT - 16), 2)

    def _draw_player(self, rect, look=(0, 0)):
        """Rubber-hose hero. Its colors depend on the change_player_color param.
        look = (dx, dy): the face turns towards the direction of movement."""
        _, main, dark, light = self.PLAYER_COLORS[self._player_color]
        lx, ly = look
        pygame.draw.rect(self._screen, self.INK, rect, border_radius=12)
        inner = rect.inflate(-6, -6)
        pygame.draw.rect(self._screen, main, inner, border_radius=9)
        pygame.draw.rect(
            self._screen, dark,
            (inner.left, inner.centery + 8, inner.width, inner.height // 2 - 8),
            border_bottom_left_radius=9, border_bottom_right_radius=9)
        pygame.draw.rect(self._screen, light,
                         (inner.left + 5, inner.top + 4, 12, 5), border_radius=3)

        side = 1 if lx >= 0 else -1
        for ex in (rect.centerx - 9, rect.centerx + 9):
            ex += lx * 3
            ey = rect.top + 20 + ly * 4
            pygame.draw.ellipse(self._screen, self.INK, (ex - 5, ey - 8, 10, 16))
            pygame.draw.polygon(self._screen, self.WHITE,
                                [(ex, ey), (ex + 4 * side, ey - 6),
                                 (ex + 4 * side, ey + 1)])

        mouth = pygame.Rect(0, 0, 14, 8)
        mouth.center = (rect.centerx + lx * 3, rect.top + 38 + ly * 3)
        pygame.draw.ellipse(self._screen, self.INK, mouth)
        pygame.draw.ellipse(self._screen, self.RED,
                            mouth.inflate(-6, -3).move(0, 2))

    def _draw_obstacle(self, rect, direction=(0, 1)):
        """Grumpy red crate with speed lines trailing behind its movement."""
        streak = int(self._obstacle_speed * 3)
        dx, dy = direction
        trail = (190, 160, 110)
        if dx == 0:                   # moves vertically
            for x in (rect.left + 10, rect.centerx, rect.right - 10):
                start = rect.top - 6 if dy > 0 else rect.bottom + 6
                pygame.draw.line(self._screen, trail, (x, start),
                                 (x, start - dy * streak), 2)
        else:                         # moves horizontally
            for y in (rect.top + 6, rect.centery, rect.bottom - 6):
                start = rect.left - 6 if dx > 0 else rect.right + 6
                pygame.draw.line(self._screen, trail, (start, y),
                                 (start - dx * streak, y), 2)
        pygame.draw.rect(self._screen, self.INK, rect, border_radius=6)
        inner = rect.inflate(-6, -6)
        pygame.draw.rect(self._screen, self.RED, inner, border_radius=4)
        pygame.draw.rect(self._screen, self.RED_DARK,
                         (inner.left, inner.bottom - 6, inner.width, 6),
                         border_bottom_left_radius=4, border_bottom_right_radius=4)
        for x in range(inner.left + 8, inner.right - 6, 14):
            pygame.draw.line(self._screen, self.RED_DARK,
                             (x, inner.top + 2), (x - 4, inner.top + 6), 2)
        ey = rect.centery + 2
        for sign in (-1, 1):
            ex = rect.centerx + sign * 9
            pygame.draw.circle(self._screen, self.WHITE, (ex, ey), 5)
            pygame.draw.circle(self._screen, self.INK, (ex, ey + 1), 2)
            pygame.draw.line(self._screen, self.INK,
                             (ex - sign * 6, ey - 8), (ex + sign * 5, ey - 3), 3)

    def _draw_coin(self, coin, t):
        """Spinning gold coin."""
        pygame.draw.circle(self._screen, (250, 226, 150), coin.center, 19)
        spin = abs(math.cos(t * 0.006 + coin.x))
        width = max(6, int(self.COIN_SIZE * spin))
        outer = pygame.Rect(0, 0, width, self.COIN_SIZE)
        outer.center = coin.center
        pygame.draw.ellipse(self._screen, self.INK, outer)
        inner = outer.inflate(-6, -6)
        if inner.width > 1:
            pygame.draw.ellipse(self._screen, self.YELLOW, inner)
        ring = outer.inflate(-12, -12)
        if ring.width > 4:
            pygame.draw.ellipse(self._screen, self.GOLD, ring, 2)
        if width > 14:
            pygame.draw.circle(self._screen, self.WHITE,
                               (outer.centerx - 3, outer.centery - 5), 2)


if __name__ == '__main__':
    try:
        node = GameNode()
        node.main()
    except rospy.ROSInterruptException:
        pass
