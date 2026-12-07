import math


def circle_rect_collide(x, y, r, rect):
    rx, ry, rw, rh = rect
    nearest_x = max(rx, min(x, rx + rw))
    nearest_y = max(ry, min(y, ry + rh))
    dx = x - nearest_x
    dy = y - nearest_y
    return dx * dx + dy * dy <= r * r


def segment_hits_obstacle(x1, y1, x2, y2, radius, obstacles):
    dx = x2 - x1
    dy = y2 - y1
    seg_len = math.hypot(dx, dy)
    if seg_len < 1e-6:
        return any(circle_rect_collide(x1, y1, radius, rect) for rect in obstacles)
    ux = dx / seg_len
    uy = dy / seg_len
    for rect in obstacles:
        if _segment_rect(x1, y1, ux, uy, seg_len + radius, rect):
            return True
    return False


def _segment_rect(px, py, ux, uy, max_dist, rect):
    rx, ry, rw, rh = rect
    if circle_rect_collide(px, py, 1.0, rect):
        return True
    t_min = 0.0
    t_max = max_dist
    for p, u, lo, hi in ((px, ux, rx, rx + rw), (py, uy, ry, ry + rh)):
        if abs(u) < 1e-9:
            if p < lo or p > hi:
                return False
        else:
            t1 = (lo - p) / u
            t2 = (hi - p) / u
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return False
    return True


def ray_circle(px, py, dx, dy, cx, cy, radius, max_dist):
    fx = cx - px
    fy = cy - py
    t = fx * dx + fy * dy
    if t < 0 or t > max_dist:
        return None
    closest_x = px + dx * t
    closest_y = py + dy * t
    dist = math.hypot(cx - closest_x, cy - closest_y)
    if dist > radius:
        return None
    hit_t = t - math.sqrt(max(0.0, radius * radius - dist * dist))
    return max(0.0, hit_t)


def ray_rect(px, py, dx, dy, rect, max_dist):
    rx, ry, rw, rh = rect
    t_min, t_max = 0.0, max_dist
    for p, u, lo, hi in ((px, dx, rx, rx + rw), (py, dy, ry, ry + rh)):
        if abs(u) < 1e-9:
            if p < lo or p > hi:
                return None
        else:
            t1 = (lo - p) / u
            t2 = (hi - p) / u
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return None
    return t_min


def cast_ray(px, py, angle, max_dist, obstacles):
    """Возвращает (dist, obstacle, point) для ближайшего пересечения луча с препятствием."""
    dx = math.cos(angle)
    dy = math.sin(angle)
    best = None
    for rect in obstacles:
        hit_t = ray_rect(px, py, dx, dy, rect, max_dist)
        if hit_t is not None and (best is None or hit_t < best[0]):
            best = (hit_t, rect, (px + dx * hit_t, py + dy * hit_t))
    return best
