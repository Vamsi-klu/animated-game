import pygame
import math
import random
import time
import numpy as np
from collections import deque
from typing import List, Tuple, Optional
from dataclasses import dataclass, field
from enum import Enum

# Initialize Pygame
pygame.init()

# Constants
SCREEN_WIDTH = 1400
SCREEN_HEIGHT = 900
FPS = 60
BACKGROUND_COLOR = (5, 5, 20)
STAR_COLOR = (255, 255, 255)
EARTH_COLOR = (100, 149, 237)
MARS_COLOR = (205, 92, 92)
MOON_COLOR = (192, 192, 192)

# Physics constants
C = 299792458  # Speed of light in m/s (scaled for game)
GAME_C = 800   # Game speed of light in pixels/second
EARTH_MARS_DISTANCE = 225000000000  # meters (scaled to game units)
GAME_EARTH_MARS_DISTANCE = 1200  # pixels

class LaunchLocation(Enum):
    EARTH = "Earth"
    MARS = "Mars"
    MOON = "Moon"
    ASTEROID = "Asteroid"

@dataclass
class Position:
    x: float
    y: float

@dataclass
class Velocity:
    x: float
    y: float


# --- Screen Shake System ---
class ScreenShake:
    """Camera shake effect triggered by explosions and impacts."""
    def __init__(self):
        self.trauma = 0.0  # 0-1 intensity, decays over time
        self.decay_rate = 3.0  # trauma units per second
        self.max_offset = 12  # max pixel displacement
        self.offset_x = 0.0
        self.offset_y = 0.0

    def add_trauma(self, amount: float):
        self.trauma = min(1.0, self.trauma + amount)

    def update(self, dt: float):
        if self.trauma > 0:
            shake = self.trauma * self.trauma  # quadratic for snappy falloff
            self.offset_x = random.uniform(-1, 1) * shake * self.max_offset
            self.offset_y = random.uniform(-1, 1) * shake * self.max_offset
            self.trauma = max(0.0, self.trauma - self.decay_rate * dt)
        else:
            self.offset_x = 0.0
            self.offset_y = 0.0

    def get_offset(self) -> Tuple[float, float]:
        return self.offset_x, self.offset_y


# --- Shockwave Effect ---
class Shockwave:
    """Expanding ring that propagates outward from an explosion."""
    def __init__(self, x: float, y: float, max_radius: float = 120, speed: float = 250):
        self.x = x
        self.y = y
        self.radius = 0.0
        self.max_radius = max_radius
        self.speed = speed
        self.active = True

    def update(self, dt: float):
        if not self.active:
            return
        self.radius += self.speed * dt
        if self.radius >= self.max_radius:
            self.active = False

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if not self.active:
            return
        progress = self.radius / self.max_radius
        alpha = 1.0 - progress
        thickness = max(1, int(3 * alpha))
        color = (int(255 * alpha), int(200 * alpha), int(100 * alpha))
        pygame.draw.circle(screen, color,
                           (int(self.x + offset[0]), int(self.y + offset[1])),
                           int(self.radius), thickness)


# --- Floating Score Popup ---
class ScorePopup:
    """Animated text that floats upward and fades out at kill locations."""
    def __init__(self, x: float, y: float, text: str, color: Tuple[int, int, int] = (255, 255, 100)):
        self.x = x
        self.y = y
        self.text = text
        self.color = color
        self.lifetime = 1.5
        self.elapsed = 0.0
        self.active = True
        self.rise_speed = 40  # pixels per second

    def update(self, dt: float):
        if not self.active:
            return
        self.elapsed += dt
        self.y -= self.rise_speed * dt
        if self.elapsed >= self.lifetime:
            self.active = False

    def draw(self, screen, font, offset: Tuple[float, float] = (0, 0)):
        if not self.active:
            return
        alpha = 1.0 - (self.elapsed / self.lifetime)
        color = tuple(int(c * alpha) for c in self.color)
        text_surface = font.render(self.text, True, color)
        screen.blit(text_surface, (int(self.x + offset[0]) - text_surface.get_width() // 2,
                                   int(self.y + offset[1])))


# --- Shooting Star ---
class ShootingStar:
    """Rare fast-moving streak across the background for atmosphere."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.x = random.randint(0, SCREEN_WIDTH)
        self.y = random.randint(0, SCREEN_HEIGHT // 2)
        angle = random.uniform(0.3, 0.8)  # shallow diagonal
        speed = random.uniform(400, 900)
        self.vx = math.cos(angle) * speed
        self.vy = math.sin(angle) * speed
        self.tail_length = random.randint(30, 80)
        self.life = random.uniform(0.4, 1.0)
        self.elapsed = 0.0
        self.active = True

    def update(self, dt: float):
        if not self.active:
            return
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.elapsed += dt
        if self.elapsed >= self.life or self.x > SCREEN_WIDTH + 50 or self.y > SCREEN_HEIGHT + 50:
            self.active = False

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if not self.active:
            return
        alpha = 1.0 - (self.elapsed / self.life)
        color = (int(255 * alpha), int(255 * alpha), int(240 * alpha))
        # Tail end
        speed = math.sqrt(self.vx ** 2 + self.vy ** 2)
        if speed == 0:
            return
        dx = -self.vx / speed * self.tail_length
        dy = -self.vy / speed * self.tail_length
        ox, oy = offset
        pygame.draw.line(screen, color,
                         (int(self.x + ox), int(self.y + oy)),
                         (int(self.x + dx + ox), int(self.y + dy + oy)), 1)
        # Bright head
        head_color = (int(255 * alpha), int(255 * alpha), int(255 * alpha))
        pygame.draw.circle(screen, head_color, (int(self.x + ox), int(self.y + oy)), 2)


# --- Wave Transition Overlay ---
class WaveTransition:
    """Animated overlay announcing a new wave."""
    def __init__(self):
        self.active = False
        self.wave_number = 0
        self.elapsed = 0.0
        self.duration = 2.5  # seconds
        self.font_large = pygame.font.Font(None, 72)
        self.font_sub = pygame.font.Font(None, 36)

    def trigger(self, wave_number: int):
        self.active = True
        self.wave_number = wave_number
        self.elapsed = 0.0

    def update(self, dt: float):
        if not self.active:
            return
        self.elapsed += dt
        if self.elapsed >= self.duration:
            self.active = False

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if not self.active:
            return
        progress = self.elapsed / self.duration

        # Fade in then out
        if progress < 0.3:
            alpha = progress / 0.3
        elif progress < 0.7:
            alpha = 1.0
        else:
            alpha = 1.0 - (progress - 0.7) / 0.3

        # Scale effect: text grows slightly then settles
        scale_factor = 1.0 + 0.2 * math.sin(progress * math.pi)

        color = (int(255 * alpha), int(200 * alpha), int(50 * alpha))
        sub_color = (int(200 * alpha), int(200 * alpha), int(200 * alpha))

        main_text = self.font_large.render(f"WAVE {self.wave_number}", True, color)
        sub_text = self.font_sub.render("Incoming!", True, sub_color)

        # Center on screen
        mx = SCREEN_WIDTH // 2 - main_text.get_width() // 2
        my = SCREEN_HEIGHT // 2 - main_text.get_height() // 2 - 20
        sx = SCREEN_WIDTH // 2 - sub_text.get_width() // 2
        sy = my + main_text.get_height() + 5

        screen.blit(main_text, (int(mx + offset[0]), int(my + offset[1])))
        screen.blit(sub_text, (int(sx + offset[0]), int(sy + offset[1])))


class Particle:
    def __init__(self, x: float, y: float, vx: float, vy: float,
                 life: int, color: Tuple[int, int, int], particle_type: str = "explosion"):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = life
        self.color = color
        self.particle_type = particle_type
        self.size = random.uniform(1, 4)

    def update(self):
        self.x += self.vx
        self.y += self.vy
        self.life -= 1

        if self.particle_type == "explosion":
            self.vx *= 0.98
            self.vy *= 0.98
            self.vy += 0.5  # Gravity effect
        elif self.particle_type == "thruster":
            self.vx *= 0.95
            self.vy *= 0.95
        elif self.particle_type == "sparkle":
            self.vx *= 0.99
            self.vy *= 0.99
        elif self.particle_type == "flash":
            # Flash particles expand quickly then die
            self.vx *= 0.85
            self.vy *= 0.85

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if self.life > 0:
            alpha = self.life / self.max_life
            current_size = int(self.size * alpha) + 1
            color = tuple(max(0, min(255, int(c * alpha))) for c in self.color)

            ox, oy = offset
            px, py = int(self.x + ox), int(self.y + oy)

            if self.particle_type == "sparkle":
                # Draw twinkling stars
                if random.random() < 0.7:
                    pygame.draw.circle(screen, color, (px, py), current_size)
            elif self.particle_type == "flash":
                # Bright flash particle — larger, brighter
                flash_size = int(self.size * alpha * 2) + 2
                pygame.draw.circle(screen, color, (px, py), flash_size)
            else:
                pygame.draw.circle(screen, color, (px, py), current_size)

class RelativisticMissile:
    def __init__(self, start_pos: Position, target_pos: Position,
                 launch_location: LaunchLocation, velocity_fraction: float = 0.1):
        self.start_pos = start_pos
        self.current_pos = Position(start_pos.x, start_pos.y)
        self.target_pos = target_pos
        self.launch_location = launch_location
        self.velocity_fraction = velocity_fraction  # Fraction of speed of light

        # Calculate distance and time
        dx = target_pos.x - start_pos.x
        dy = target_pos.y - start_pos.y
        distance = math.sqrt(dx*dx + dy*dy)

        # Calculate relativistic velocity
        self.speed = GAME_C * velocity_fraction
        self.velocity = Velocity(
            (dx / distance) * self.speed if distance > 0 else 0,
            (dy / distance) * self.speed if distance > 0 else 0
        )

        # Time dilation factor (gamma)
        self.gamma = 1 / math.sqrt(1 - velocity_fraction**2) if velocity_fraction < 1 else 1

        # Travel time accounting for relativity
        self.travel_time = distance / self.speed * self.gamma
        self.time_elapsed = 0
        self.active = True

        # Visual properties — use deque for O(1) popleft
        self.trail: deque = deque(maxlen=25)

    def update(self, dt: float):
        if not self.active:
            return

        # Update position using relativistic time
        proper_time = dt / self.gamma
        self.time_elapsed += proper_time

        self.current_pos.x += self.velocity.x * proper_time
        self.current_pos.y += self.velocity.y * proper_time

        # Add to trail (deque auto-evicts oldest when maxlen exceeded)
        self.trail.append(Position(self.current_pos.x, self.current_pos.y))

        # Check if reached target
        dx = self.target_pos.x - self.current_pos.x
        dy = self.target_pos.y - self.current_pos.y
        if math.sqrt(dx*dx + dy*dy) < 10:
            self.active = False

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if not self.active:
            return

        ox, oy = offset
        trail_len = len(self.trail)
        if trail_len == 0:
            return

        # Draw trail with fading effect and enhanced visuals
        for i, pos in enumerate(self.trail):
            alpha = (i + 1) / trail_len
            size = int(alpha * 6) + 1

            # Color based on launch location with enhanced effects
            if self.launch_location == LaunchLocation.EARTH:
                color = (0, int(255 * alpha), int(255 * alpha))
                glow_color = (0, int(100 * alpha), int(150 * alpha))
            elif self.launch_location == LaunchLocation.MARS:
                color = (int(255 * alpha), int(100 * alpha), 0)
                glow_color = (int(150 * alpha), int(50 * alpha), 0)
            elif self.launch_location == LaunchLocation.MOON:
                color = (int(200 * alpha), int(200 * alpha), int(200 * alpha))
                glow_color = (int(100 * alpha), int(100 * alpha), int(150 * alpha))
            else:
                color = (int(255 * alpha), int(255 * alpha), 0)
                glow_color = (int(150 * alpha), int(150 * alpha), 0)

            # Draw glow effect
            px, py = int(pos.x + ox), int(pos.y + oy)
            if size > 2:
                pygame.draw.circle(screen, glow_color, (px, py), size + 2)
            pygame.draw.circle(screen, color, (px, py), size)

        # --- Doppler color shift (physically accurate) ---
        # Approaching → blue shift, receding → red shift
        # For game simplicity: high speed = stronger shift toward red (receding enemy)
        missile_color = (200, 200, 255)  # default cool white
        glow_color = (180, 180, 255)

        if self.velocity_fraction > 0.5:
            # Strong red shift for very high speed
            missile_color = (255, 80, 80)
            glow_color = (255, 120, 120)
        elif self.velocity_fraction > 0.3:
            # Moderate blue-white shift
            t = (self.velocity_fraction - 0.3) / 0.2  # 0..1
            missile_color = (int(200 + 55 * t), int(200 - 80 * t), int(255 - 100 * t))
            glow_color = (int(180 + 75 * t), int(180 - 40 * t), int(255 - 70 * t))

        mx, my = int(self.current_pos.x + ox), int(self.current_pos.y + oy)

        # --- Length contraction visual ---
        # At high speeds, the missile appears squashed along travel direction
        if self.velocity_fraction > 0.3:
            contraction = math.sqrt(1 - self.velocity_fraction ** 2)  # Lorentz factor
            # Draw an ellipse instead of a circle
            speed_mag = math.sqrt(self.velocity.x ** 2 + self.velocity.y ** 2)
            if speed_mag > 0:
                angle = math.atan2(self.velocity.y, self.velocity.x)
                # Semi-axes: contracted along velocity, normal perpendicular
                a = int(8 * contraction)  # along direction (contracted)
                b = 8  # perpendicular (unchanged)
                a = max(2, a)
                # Draw rotated ellipse using a surface
                ellipse_surface = pygame.Surface((a * 2, b * 2), pygame.SRCALPHA)
                pygame.draw.ellipse(ellipse_surface, glow_color + (180,), (0, 0, a * 2, b * 2))
                pygame.draw.ellipse(ellipse_surface, missile_color, (2, 2, a * 2 - 4, b * 2 - 4))
                rotated = pygame.transform.rotate(ellipse_surface, -math.degrees(angle))
                rect = rotated.get_rect(center=(mx, my))
                screen.blit(rotated, rect)
            else:
                pygame.draw.circle(screen, glow_color, (mx, my), 8)
                pygame.draw.circle(screen, missile_color, (mx, my), 6)
        else:
            # Draw missile with glow (normal circle for slow missiles)
            pygame.draw.circle(screen, glow_color, (mx, my), 8)
            pygame.draw.circle(screen, missile_color, (mx, my), 6)

        # Add velocity indicator streak
        if self.velocity_fraction > 0.4:
            streak_length = int(self.velocity_fraction * 20)
            end_x = self.current_pos.x - (self.velocity.x / abs(self.velocity.x) * streak_length if self.velocity.x != 0 else 0)
            end_y = self.current_pos.y - (self.velocity.y / abs(self.velocity.y) * streak_length if self.velocity.y != 0 else 0)
            pygame.draw.line(screen, missile_color,
                           (mx, my),
                           (int(end_x + ox), int(end_y + oy)), 2)

class DefenseMissile:
    def __init__(self, start_pos: Position, target_pos: Position):
        self.pos = Position(start_pos.x, start_pos.y)
        self.target_pos = target_pos

        dx = target_pos.x - start_pos.x
        dy = target_pos.y - start_pos.y
        distance = math.sqrt(dx*dx + dy*dy)

        speed = 400
        self.velocity = Velocity(
            (dx / distance) * speed if distance > 0 else 0,
            (dy / distance) * speed if distance > 0 else 0
        )

        self.active = True
        self.explosion_timer = 0
        self.exploded = False

        # Trail for defense missiles
        self.trail: deque = deque(maxlen=15)

    def update(self, dt: float):
        if not self.active:
            return

        if not self.exploded:
            self.pos.x += self.velocity.x * dt
            self.pos.y += self.velocity.y * dt

            # Record trail
            self.trail.append(Position(self.pos.x, self.pos.y))

            # Check if reached target
            dx = self.target_pos.x - self.pos.x
            dy = self.target_pos.y - self.pos.y
            if math.sqrt(dx*dx + dy*dy) < 20:
                self.exploded = True
        else:
            self.explosion_timer += dt
            if self.explosion_timer > 2.0:
                self.active = False

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if not self.active:
            return

        ox, oy = offset

        if not self.exploded:
            # Draw defense missile trail (green fading)
            trail_len = len(self.trail)
            for i, pos in enumerate(self.trail):
                alpha = (i + 1) / max(trail_len, 1)
                trail_color = (0, int(200 * alpha), 0)
                trail_size = max(1, int(alpha * 3))
                pygame.draw.circle(screen, trail_color,
                                   (int(pos.x + ox), int(pos.y + oy)), trail_size)

            # Missile head
            pygame.draw.circle(screen, (0, 255, 0),
                             (int(self.pos.x + ox), int(self.pos.y + oy)), 3)
        else:
            # Multi-phase explosion animation
            explosion_radius = int(self.explosion_timer * 50)
            if explosion_radius < 100:
                alpha = 1 - (self.explosion_timer / 2.0)

                # Outer ring (expanding)
                outer_color = (int(255 * alpha), int(255 * alpha), int(100 * alpha))
                pygame.draw.circle(screen, outer_color,
                                 (int(self.pos.x + ox), int(self.pos.y + oy)),
                                 explosion_radius, 2)

                # Inner bright core (shrinks as outer expands)
                if self.explosion_timer < 0.5:
                    core_alpha = 1.0 - self.explosion_timer * 2
                    core_radius = max(1, int(20 * core_alpha))
                    core_color = (int(255 * core_alpha), int(255 * core_alpha), int(200 * core_alpha))
                    pygame.draw.circle(screen, core_color,
                                       (int(self.pos.x + ox), int(self.pos.y + oy)),
                                       core_radius)

                # Secondary ring (delayed, slightly smaller)
                if self.explosion_timer > 0.15:
                    inner_t = self.explosion_timer - 0.15
                    inner_radius = int(inner_t * 40)
                    inner_alpha = max(0, 1 - inner_t / 1.5)
                    if inner_radius < 80 and inner_alpha > 0:
                        inner_color = (int(200 * inner_alpha), int(150 * inner_alpha), int(50 * inner_alpha))
                        pygame.draw.circle(screen, inner_color,
                                           (int(self.pos.x + ox), int(self.pos.y + oy)),
                                           inner_radius, 1)

class CelestialBody:
    def __init__(self, name: str, pos: Position, radius: int, color: Tuple[int, int, int],
                 orbit_center: Optional[Position] = None, orbit_radius: float = 0, orbit_speed: float = 0):
        self.name = name
        self.pos = pos
        self.radius = radius
        self.color = color
        self.rotation = 0
        self.atmosphere_pulse = 0

        # Orbital motion parameters
        self.orbit_center = orbit_center
        self.orbit_radius = orbit_radius
        self.orbit_speed = orbit_speed  # radians per second
        self.orbit_angle = 0.0

        # Cache font to avoid recreating every frame
        self._label_font = pygame.font.Font(None, 20)

    def update(self, dt: float):
        self.rotation += dt * 20  # Slow rotation
        self.atmosphere_pulse += dt * 3

        # Orbital motion
        if self.orbit_center and self.orbit_radius > 0:
            self.orbit_angle += self.orbit_speed * dt
            self.pos.x = self.orbit_center.x + math.cos(self.orbit_angle) * self.orbit_radius
            self.pos.y = self.orbit_center.y + math.sin(self.orbit_angle) * self.orbit_radius

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        ox, oy = offset
        cx, cy = int(self.pos.x + ox), int(self.pos.y + oy)

        # Draw orbit path (faint dotted line) if orbiting
        if self.orbit_center and self.orbit_radius > 0:
            orbit_color = (30, 30, 60)
            pygame.draw.circle(screen, orbit_color,
                               (int(self.orbit_center.x + ox), int(self.orbit_center.y + oy)),
                               int(self.orbit_radius), 1)

        # Draw multiple atmospheric layers for depth
        for i in range(3):
            glow_radius = self.radius + 8 + i * 3
            pulse_factor = 0.7 + 0.3 * math.sin(self.atmosphere_pulse + i)
            glow_color = tuple(int(c // (4 - i) * pulse_factor) for c in self.color)
            pygame.draw.circle(screen, glow_color, (cx, cy), glow_radius, 1)

        # Draw main body with gradient effect
        for i in range(self.radius, 0, -2):
            factor = i / self.radius
            body_color = tuple(int(c * factor) for c in self.color)
            pygame.draw.circle(screen, body_color, (cx, cy), i)

        # Add surface features based on body type
        if self.name == "Earth":
            # Draw continents as darker patches
            continent_color = tuple(c // 2 for c in self.color)
            for angle in [0, 1.2, 2.8, 4.5]:
                x_offset = math.cos(angle + self.rotation * 0.01) * (self.radius - 5)
                y_offset = math.sin(angle + self.rotation * 0.01) * (self.radius - 8)
                pygame.draw.circle(screen, continent_color,
                                 (int(cx + x_offset), int(cy + y_offset)), 6)
        elif self.name == "Mars":
            # Draw polar ice caps
            ice_color = (255, 255, 255)
            pygame.draw.circle(screen, ice_color,
                             (cx, cy - self.radius + 3), 4)
            pygame.draw.circle(screen, ice_color,
                             (cx, cy + self.radius - 3), 3)

        # Draw name label
        name_surface = self._label_font.render(self.name, True, (255, 255, 255))
        text_rect = name_surface.get_rect()
        text_rect.center = (cx, cy + self.radius + 20)
        screen.blit(name_surface, text_rect)

class PredictiveReticle:
    def __init__(self):
        self.visible = False
        self.pos = Position(0, 0)
        self.confidence = 0
        self.best_intercept_time = 0
        self.predicted_positions = []

    def update(self, mouse_pos: Tuple[int, int], incoming_missiles: List[RelativisticMissile]):
        self.pos.x, self.pos.y = mouse_pos
        self.predicted_positions = []

        # Calculate confidence based on potential intercepts
        self.confidence = 0
        best_time = float('inf')

        for missile in incoming_missiles:
            if missile.active:
                # Calculate intercept prediction
                dx = missile.current_pos.x - self.pos.x
                dy = missile.current_pos.y - self.pos.y
                distance = math.sqrt(dx*dx + dy*dy)

                # Predict multiple time steps for better accuracy
                for time_step in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]:
                    # Predict missile position accounting for relativity
                    proper_time_step = time_step / missile.gamma
                    future_x = missile.current_pos.x + missile.velocity.x * proper_time_step
                    future_y = missile.current_pos.y + missile.velocity.y * proper_time_step

                    # Calculate if defense missile can reach that point
                    defense_distance = math.sqrt((future_x - self.pos.x)**2 + (future_y - self.pos.y)**2)
                    defense_time = defense_distance / 400  # Defense missile speed

                    # Check if timing matches
                    time_diff = abs(defense_time - time_step)
                    if time_diff < 0.3:  # Within acceptable timing window
                        confidence_boost = (0.3 - time_diff) / 0.3
                        self.confidence += confidence_boost * 0.4

                        # Store prediction for visualization
                        self.predicted_positions.append((future_x, future_y, confidence_boost))

                        if time_step < best_time:
                            best_time = time_step

        self.confidence = min(self.confidence, 1.0)
        self.best_intercept_time = best_time if best_time != float('inf') else 0
        self.visible = True

    def draw(self, screen, offset: Tuple[float, float] = (0, 0)):
        if not self.visible:
            return

        ox, oy = offset

        # Draw predicted intercept positions
        for pred_x, pred_y, confidence in self.predicted_positions:
            pred_color = (int(255 * confidence), int(255 * confidence), 0)
            pygame.draw.circle(screen, pred_color, (int(pred_x + ox), int(pred_y + oy)), 8, 2)

        # Draw reticle with confidence-based color
        color_intensity = int(255 * self.confidence)
        reticle_color = (color_intensity, 255 - color_intensity, 0)

        # Enhanced crosshairs with timing indicator
        line_width = 3 if self.confidence > 0.5 else 2
        crosshair_size = 25 + int(self.confidence * 10)

        px, py = int(self.pos.x + ox), int(self.pos.y + oy)

        pygame.draw.line(screen, reticle_color,
                        (px - crosshair_size, py),
                        (px + crosshair_size, py), line_width)
        pygame.draw.line(screen, reticle_color,
                        (px, py - crosshair_size),
                        (px, py + crosshair_size), line_width)

        # Draw circle with pulsing effect
        pulse_factor = 0.8 + 0.2 * math.sin(time.time() * 10)
        circle_radius = int(15 * pulse_factor)
        pygame.draw.circle(screen, reticle_color, (px, py), circle_radius, 2)

        # Draw timing info if good intercept available
        if self.confidence > 0.3 and self.best_intercept_time > 0:
            font = pygame.font.Font(None, 20)
            time_text = font.render(f"T-{self.best_intercept_time:.1f}s", True, reticle_color)
            screen.blit(time_text, (px + 20, py - 30))

class RelativisticMissileCommand:
    def __init__(self):
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        pygame.display.set_caption("Relativistic Missile Command")
        self.clock = pygame.time.Clock()
        self.running = True

        # Game objects
        self.incoming_missiles: List[RelativisticMissile] = []
        self.defense_missiles: List[DefenseMissile] = []
        self.particles: List[Particle] = []
        self.shockwaves: List[Shockwave] = []
        self.score_popups: List[ScorePopup] = []
        self.stars = self.generate_stars()

        # Dynamic background elements
        self.shooting_stars: List[ShootingStar] = []
        self.shooting_star_timer = 0.0
        self.nebula_points = self._generate_nebula()

        # Screen shake
        self.screen_shake = ScreenShake()

        # Wave transition
        self.wave_transition = WaveTransition()

        # Celestial bodies — Moon orbits Earth
        self.earth = CelestialBody("Earth", Position(200, SCREEN_HEIGHT - 100), 30, EARTH_COLOR)
        self.mars = CelestialBody("Mars", Position(SCREEN_WIDTH - 200, 150), 25, MARS_COLOR)
        self.moon = CelestialBody("Moon", Position(300, SCREEN_HEIGHT - 200), 15, MOON_COLOR,
                                  orbit_center=Position(200, SCREEN_HEIGHT - 100),
                                  orbit_radius=110, orbit_speed=0.4)

        self.celestial_bodies = [self.earth, self.mars, self.moon]

        # UI elements
        self.reticle = PredictiveReticle()
        self.font = pygame.font.Font(None, 36)
        self.small_font = pygame.font.Font(None, 24)
        self.popup_font = pygame.font.Font(None, 28)

        # Game state
        self.score = 0
        self.cities_remaining = 6
        self.wave = 1
        self.spawn_timer = 0
        self.spawn_interval = 3.0

        # Cities to defend (with persistent window lights)
        self.cities = []
        self.city_lights = {}  # city index -> list of (offset_x, offset_y, blink_phase)
        for i in range(6):
            x = 150 + i * 200
            y = SCREEN_HEIGHT - 50
            self.cities.append(Position(x, y))
            # Pre-generate window light positions for each city
            lights = []
            for _ in range(random.randint(4, 8)):
                lx = random.randint(-10, 10)
                ly = random.randint(5, 18)
                phase = random.uniform(0, 2 * math.pi)
                lights.append((lx, ly, phase))
            self.city_lights[i] = lights

    def _generate_nebula(self) -> List[Tuple[float, float, Tuple[int, int, int], int]]:
        """Generate faint nebula cloud positions for background depth."""
        points = []
        # A few nebula clusters
        for _ in range(3):
            cx = random.randint(100, SCREEN_WIDTH - 100)
            cy = random.randint(50, SCREEN_HEIGHT - 200)
            base_color = random.choice([
                (30, 10, 40),   # purple
                (10, 20, 40),   # blue
                (40, 15, 15),   # red
            ])
            for _ in range(random.randint(15, 30)):
                x = cx + random.gauss(0, 60)
                y = cy + random.gauss(0, 40)
                r = random.randint(8, 30)
                points.append((x, y, base_color, r))
        return points

    def generate_stars(self) -> List[Position]:
        stars = []
        for _ in range(200):
            x = random.randint(0, SCREEN_WIDTH)
            y = random.randint(0, SCREEN_HEIGHT)
            stars.append(Position(x, y))
        return stars

    def spawn_missile(self):
        # Choose random launch location
        launch_locations = list(LaunchLocation)
        launch_loc = random.choice(launch_locations)

        # Set start position based on launch location
        if launch_loc == LaunchLocation.EARTH:
            start_pos = Position(self.earth.pos.x, self.earth.pos.y)
        elif launch_loc == LaunchLocation.MARS:
            start_pos = Position(self.mars.pos.x, self.mars.pos.y)
        elif launch_loc == LaunchLocation.MOON:
            start_pos = Position(self.moon.pos.x, self.moon.pos.y)
        else:  # Asteroid
            start_pos = Position(random.randint(0, SCREEN_WIDTH), 0)

        # Choose random target city
        if self.cities:
            target_city = random.choice(self.cities)
            target_pos = Position(target_city.x, target_city.y)
        else:
            target_pos = Position(random.randint(100, SCREEN_WIDTH-100), SCREEN_HEIGHT-50)

        # Vary velocity based on distance and difficulty with more realistic relativistic scaling
        base_velocity = 0.1 + (self.wave - 1) * 0.03  # Slower progression for balance
        distance_factor = 1.0

        if launch_loc == LaunchLocation.MARS:
            distance_factor = 0.8  # Slightly slower for long distance
            base_velocity += 0.05  # But higher base speed for challenge
        elif launch_loc == LaunchLocation.MOON:
            distance_factor = 1.2  # Faster for short distance
        elif launch_loc == LaunchLocation.ASTEROID:
            distance_factor = random.uniform(0.6, 1.4)  # Random for unpredictability

        velocity_fraction = min(base_velocity * distance_factor, 0.75)  # Cap at 75% light speed

        missile = RelativisticMissile(start_pos, target_pos, launch_loc, velocity_fraction)
        self.incoming_missiles.append(missile)

    def fire_defense_missile(self, target_pos: Position):
        # Find nearest launcher (for now, just use Earth)
        start_pos = Position(self.earth.pos.x, self.earth.pos.y)
        defense_missile = DefenseMissile(start_pos, target_pos)
        self.defense_missiles.append(defense_missile)

    def check_collisions(self):
        for def_missile in self.defense_missiles:
            if def_missile.exploded and def_missile.active:
                explosion_radius = def_missile.explosion_timer * 50

                for inc_missile in self.incoming_missiles:
                    if inc_missile.active:
                        dx = inc_missile.current_pos.x - def_missile.pos.x
                        dy = inc_missile.current_pos.y - def_missile.pos.y
                        distance = math.sqrt(dx*dx + dy*dy)

                        if distance < explosion_radius:
                            inc_missile.active = False
                            self.score += 100
                            self.create_explosion_particles(inc_missile.current_pos)

                            # Dynamic feedback: shockwave + shake + popup
                            self.shockwaves.append(Shockwave(inc_missile.current_pos.x,
                                                              inc_missile.current_pos.y))
                            self.screen_shake.add_trauma(0.3)
                            self.score_popups.append(
                                ScorePopup(inc_missile.current_pos.x, inc_missile.current_pos.y, "+100"))

        # Check missile hits on cities
        for missile in self.incoming_missiles:
            if missile.active:
                for i, city in enumerate(self.cities):
                    dx = missile.current_pos.x - city.x
                    dy = missile.current_pos.y - city.y
                    if math.sqrt(dx*dx + dy*dy) < 30:
                        missile.active = False
                        self.cities.pop(i)
                        self.cities_remaining -= 1
                        self.create_explosion_particles(city)

                        # Heavier shake + shockwave for city destruction
                        self.shockwaves.append(Shockwave(city.x, city.y, max_radius=160, speed=300))
                        self.screen_shake.add_trauma(0.6)
                        break

    def create_explosion_particles(self, pos: Position):
        # Main explosion particles
        for _ in range(30):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(50, 200)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            life = random.randint(40, 80)
            color = (255, random.randint(100, 255), random.randint(0, 50))

            particle = Particle(pos.x, pos.y, vx, vy, life, color, "explosion")
            self.particles.append(particle)

        # Add sparkle particles for extra effect
        for _ in range(15):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(20, 100)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            life = random.randint(60, 120)
            color = (255, 255, random.randint(200, 255))

            particle = Particle(pos.x, pos.y, vx, vy, life, color, "sparkle")
            self.particles.append(particle)

        # Flash burst (bright, fast-fading particles expanding outward)
        for _ in range(10):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(150, 350)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            life = random.randint(8, 15)
            color = (255, 255, 220)
            particle = Particle(pos.x, pos.y, vx, vy, life, color, "flash")
            self.particles.append(particle)

    def create_thruster_particles(self, pos: Position, direction: Velocity):
        # Create thruster particles for missiles
        for _ in range(5):
            angle = math.atan2(-direction.y, -direction.x) + random.uniform(-0.5, 0.5)
            speed = random.uniform(30, 80)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            life = random.randint(10, 25)
            color = (random.randint(100, 255), random.randint(50, 150), 0)

            particle = Particle(pos.x, pos.y, vx, vy, life, color, "thruster")
            self.particles.append(particle)

    def update(self, dt: float):
        # Spawn new missiles with adaptive difficulty
        self.spawn_timer += dt
        if self.spawn_timer >= self.spawn_interval:
            self.spawn_missile()
            self.spawn_timer = 0

            # Increase difficulty more gradually
            if self.spawn_interval > 1.5:
                self.spawn_interval -= 0.02
            elif self.spawn_interval > 1.0:
                self.spawn_interval -= 0.01

            # Advance wave every 10 missiles destroyed
            if self.score > 0 and self.score % 1000 == 0:
                self.wave += 1
                self.wave_transition.trigger(self.wave)

        # Update screen shake
        self.screen_shake.update(dt)

        # Update wave transition
        self.wave_transition.update(dt)

        # Update celestial bodies
        for body in self.celestial_bodies:
            body.update(dt)

        # Update missiles with thruster effects
        for missile in self.incoming_missiles[:]:
            # Add thruster particles for fast missiles
            if missile.velocity_fraction > 0.3 and random.random() < 0.3:
                self.create_thruster_particles(missile.current_pos, missile.velocity)

            missile.update(dt)
            if not missile.active:
                self.incoming_missiles.remove(missile)

        for missile in self.defense_missiles[:]:
            missile.update(dt)
            if not missile.active:
                self.defense_missiles.remove(missile)

        # Update particles
        for particle in self.particles[:]:
            particle.update()
            if particle.life <= 0:
                self.particles.remove(particle)

        # Update shockwaves
        for sw in self.shockwaves[:]:
            sw.update(dt)
            if not sw.active:
                self.shockwaves.remove(sw)

        # Update score popups
        for popup in self.score_popups[:]:
            popup.update(dt)
            if not popup.active:
                self.score_popups.remove(popup)

        # Update shooting stars
        self.shooting_star_timer += dt
        if self.shooting_star_timer > random.uniform(2.0, 6.0):
            self.shooting_star_timer = 0
            ss = ShootingStar()
            self.shooting_stars.append(ss)
        for ss in self.shooting_stars[:]:
            ss.update(dt)
            if not ss.active:
                self.shooting_stars.remove(ss)

        # Update reticle
        mouse_pos = pygame.mouse.get_pos()
        self.reticle.update(mouse_pos, self.incoming_missiles)

        self.check_collisions()

        # Check win/lose conditions
        if self.cities_remaining <= 0:
            self.running = False

    def draw(self):
        self.screen.fill(BACKGROUND_COLOR)

        # Get screen shake offset (applied to all world-space drawing)
        shake_offset = self.screen_shake.get_offset()

        # Draw nebula clouds (faint background depth)
        for nx, ny, nc, nr in self.nebula_points:
            nebula_surface = pygame.Surface((nr * 2, nr * 2), pygame.SRCALPHA)
            pygame.draw.circle(nebula_surface, nc + (18,), (nr, nr), nr)
            self.screen.blit(nebula_surface,
                             (int(nx - nr + shake_offset[0]), int(ny - nr + shake_offset[1])))

        # Draw animated stars with twinkling
        t = time.time()
        for star in self.stars:
            brightness = 0.5 + 0.5 * math.sin(t * 2 + star.x * 0.01)
            star_color = tuple(int(c * brightness) for c in STAR_COLOR)
            size = 1 if brightness < 0.8 else 2
            pygame.draw.circle(self.screen, star_color,
                             (int(star.x + shake_offset[0]), int(star.y + shake_offset[1])), size)

        # Draw shooting stars
        for ss in self.shooting_stars:
            ss.draw(self.screen, shake_offset)

        # Draw celestial bodies
        for body in self.celestial_bodies:
            body.draw(self.screen, shake_offset)

        # Draw enhanced cities with persistent window lights
        for i, city in enumerate(self.cities):
            ox, oy = shake_offset
            cx, cy = int(city.x + ox), int(city.y + oy)

            # City base with gradient effect
            for j in range(20, 0, -2):
                alpha = j / 20
                city_color = (int(255 * alpha), int(255 * alpha), 0)
                pygame.draw.rect(self.screen, city_color,
                               (cx - 15, cy - 10, 30, j))

            # City spire
            pygame.draw.polygon(self.screen, (255, 255, 100),
                              [(cx - 10, cy - 10),
                               (cx, cy - 25),
                               (cx + 10, cy - 10)])

            # Persistent window lights with smooth blinking
            if i in self.city_lights:
                for lx, ly, phase in self.city_lights[i]:
                    blink = 0.6 + 0.4 * math.sin(t * 1.5 + phase)
                    light_color = (int(255 * blink), int(230 * blink), int(150 * blink))
                    pygame.draw.circle(self.screen, light_color,
                                       (cx + lx, cy - ly), 1)

        # Draw missiles
        for missile in self.incoming_missiles:
            missile.draw(self.screen, shake_offset)

        for missile in self.defense_missiles:
            missile.draw(self.screen, shake_offset)

        # Draw shockwaves
        for sw in self.shockwaves:
            sw.draw(self.screen, shake_offset)

        # Draw particles
        for particle in self.particles:
            particle.draw(self.screen, shake_offset)

        # Draw score popups
        for popup in self.score_popups:
            popup.draw(self.screen, self.popup_font, shake_offset)

        # Draw reticle
        self.reticle.draw(self.screen, shake_offset)

        # Draw wave transition overlay (UI-space, no shake)
        self.wave_transition.draw(self.screen)

        # Enhanced UI with glow effects (UI-space, no shake offset)
        ui_glow_color = (100, 100, 255)

        # Draw UI background panels
        pygame.draw.rect(self.screen, (20, 20, 40), (5, 5, 250, 180), border_radius=10)
        pygame.draw.rect(self.screen, ui_glow_color, (5, 5, 250, 180), 2, border_radius=10)

        score_text = self.font.render(f"Score: {self.score}", True, (255, 255, 255))
        self.screen.blit(score_text, (15, 15))

        cities_text = self.font.render(f"Cities: {self.cities_remaining}", True, (255, 255, 255))
        self.screen.blit(cities_text, (15, 50))

        wave_text = self.font.render(f"Wave: {self.wave}", True, (255, 255, 255))
        self.screen.blit(wave_text, (15, 85))

        # Enhanced physics info
        if self.incoming_missiles:
            missile = self.incoming_missiles[0]
            gamma_text = self.small_font.render(f"Time Dilation: {missile.gamma:.2f}x", True, (200, 255, 200))
            self.screen.blit(gamma_text, (15, 120))

            speed_text = self.small_font.render(f"Velocity: {missile.velocity_fraction:.2f}c", True, (255, 200, 200))
            self.screen.blit(speed_text, (15, 140))

            # Show launch location
            loc_text = self.small_font.render(f"From: {missile.launch_location.value}", True, (200, 200, 255))
            self.screen.blit(loc_text, (15, 160))

        # Add targeting help text
        help_text = self.small_font.render("Click to fire interceptor missile", True, (150, 150, 150))
        self.screen.blit(help_text, (SCREEN_WIDTH - 250, SCREEN_HEIGHT - 25))

        pygame.display.flip()

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:  # Left click
                    mouse_pos = pygame.mouse.get_pos()
                    target_pos = Position(mouse_pos[0], mouse_pos[1])
                    self.fire_defense_missile(target_pos)

    def run(self):
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0

            self.handle_events()
            self.update(dt)
            self.draw()

        pygame.quit()

if __name__ == "__main__":
    game = RelativisticMissileCommand()
    game.run()
