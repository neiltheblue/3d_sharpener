import math
import bpy
import bmesh
from mathutils import Vector, Matrix

def get_mesh_avg_edge_length(bm):
    if not bm.edges:
        return 0.001
    total = sum(e.calc_length() for e in bm.edges)
    return total / len(bm.edges)

def run_unsharp_mask(obj, amount, blur_steps, iterations, subdivide_first):
    """
    Detail-Preserving Bilateral Edge Sharpening:
    1. Sharpens medium bevel transitions using tight-threshold bilateral normal filtering
       without flattening shallow fabric creases, rivets, or trim lines.
    2. Re-injects clamped micro-relief so fine sculpted details stay crisp.
    """
    if subdivide_first:
        sub = obj.modifiers.new(name="TempSub", type='SUBSURF')
        sub.subdivision_type = 'SIMPLE'
        sub.levels = 1
        sub.render_levels = 1
        bpy.ops.object.modifier_apply(modifier=sub.name)

    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    avg_edge_len = get_mesh_avg_edge_length(bm)
    max_disp = avg_edge_len * 0.16
    max_micro = avg_edge_len * 0.08
    neighbors = [[e.other_vert(v).index for e in v.link_edges] for v in bm.verts]

    face_neighbors = []
    for f in bm.faces:
        nbrs = set()
        for e in f.edges:
            for lf in e.link_faces:
                if lf.index != f.index:
                    nbrs.add(lf.index)
        face_neighbors.append(list(nbrs))

    sigma_n = max(0.08, min(0.20, 0.08 + (blur_steps / 30.0) * 0.12))
    inv_two_sigma_sq = 1.0 / (2.0 * sigma_n * sigma_n)
    normal_iters = max(4, min(12, int(blur_steps * 0.7)))
    vertex_iters = max(3, min(8, int(3 + amount * 2.0)))
    step_weight = min(0.40, 0.16 * amount)

    for _ in range(iterations):
        bm.normal_update()
        orig_coords = [v.co.copy() for v in bm.verts]
        face_areas = [max(f.calc_area(), 1e-12) for f in bm.faces]
        target_normals = [f.normal.copy() for f in bm.faces]

        smooth_normals = []
        for i, v in enumerate(bm.verts):
            n_sum = v.normal.copy()
            for ni in neighbors[i]:
                n_sum += bm.verts[ni].normal
            smooth_normals.append(n_sum.normalized() if n_sum.length > 1e-6 else v.normal.copy())

        for _n in range(normal_iters):
            next_normals = []
            for fi, nbrs in enumerate(face_neighbors):
                ni = target_normals[fi]
                if not nbrs:
                    next_normals.append(ni)
                    continue
                acc = ni * face_areas[fi]
                for nj_idx in nbrs:
                    nj = target_normals[nj_idx]
                    diff_sq = (ni - nj).length_squared
                    w = face_areas[nj_idx] * pow(2.718281828, -diff_sq * inv_two_sigma_sq)
                    acc += nj * w
                next_normals.append(acc.normalized() if acc.length > 1e-8 else ni)
            target_normals = next_normals

        for _v in range(vertex_iters):
            new_coords = []
            for vi, v in enumerate(bm.verts):
                if not v.link_faces:
                    new_coords.append(v.co.copy())
                    continue
                disp = Vector((0.0, 0.0, 0.0))
                total_w = 0.0
                for f in v.link_faces:
                    fn = target_normals[f.index]
                    fc = f.calc_center_median()
                    area_w = face_areas[f.index]
                    proj = (fc - v.co).dot(fn)
                    disp += fn * (proj * area_w)
                    total_w += area_w

                if total_w > 0.0:
                    candidate = v.co + (disp / total_w) * step_weight
                    total_shift = candidate - orig_coords[vi]
                    if total_shift.length > max_disp and total_shift.length > 0.0:
                        candidate = orig_coords[vi] + total_shift.normalized() * max_disp
                    new_coords.append(candidate)
                else:
                    new_coords.append(v.co.copy())

            for vi, v in enumerate(bm.verts):
                v.co = new_coords[vi]

        micro_boost = min(0.85, 0.35 + amount * 0.25)
        for vi, v in enumerate(bm.verts):
            lost_detail = orig_coords[vi] - v.co
            n = smooth_normals[vi]
            relief = lost_detail.dot(n) * micro_boost
            if relief > max_micro:
                relief = max_micro
            elif relief < -max_micro:
                relief = -max_micro
            v.co += n * relief

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

def run_curvature_pinch(obj, angle_rad, amount, iterations, subdivide_first):
    """
    Controlled Continuous-Crease Pinching:
    Tightens rounded bevels along continuous sharp edge chains without
    extruding vertices outward or creating jagged triangle fold-overs.
    """
    if subdivide_first:
        sub = obj.modifiers.new(name="TempSub", type='SUBSURF')
        sub.subdivision_type = 'SIMPLE'
        sub.levels = 1
        sub.render_levels = 1
        bpy.ops.object.modifier_apply(modifier=sub.name)

    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    avg_edge_len = get_mesh_avg_edge_length(bm)
    max_pinch_disp = avg_edge_len * 0.12

    for _ in range(iterations):
        bm.normal_update()

        sharp_edge_count = [0] * len(bm.verts)
        sharp_edge_set = set()
        for e in bm.edges:
            if len(e.link_faces) == 2:
                ang = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
                if ang >= angle_rad:
                    sharp_edge_set.add(e.index)
                    sharp_edge_count[e.verts[0].index] += 1
                    sharp_edge_count[e.verts[1].index] += 1

        crease_verts = {i for i, count in enumerate(sharp_edge_count) if count >= 2}
        if not crease_verts:
            break

        new_positions = [v.co.copy() for v in bm.verts]
        chain_smooth = min(0.20, 0.08 * amount)
        for vi in crease_verts:
            v = bm.verts[vi]
            chain_nbrs = [
                e.other_vert(v).co
                for e in v.link_edges
                if e.index in sharp_edge_set and e.other_vert(v).index in crease_verts
            ]
            if len(chain_nbrs) >= 2:
                line_mid = sum(chain_nbrs, Vector((0.0, 0.0, 0.0))) / len(chain_nbrs)
                new_positions[vi] = v.co.lerp(line_mid, chain_smooth)

        pinch_factor = min(0.18, 0.08 * amount)
        for v in bm.verts:
            if v.index in crease_verts:
                continue
            crease_nbrs = [
                e.other_vert(v).co
                for e in v.link_edges
                if e.other_vert(v).index in crease_verts
            ]
            if crease_nbrs:
                target = sum(crease_nbrs, Vector((0.0, 0.0, 0.0))) / len(crease_nbrs)
                candidate = v.co.lerp(target, pinch_factor)
                delta = candidate - v.co
                if delta.length > max_pinch_disp and delta.length > 0.0:
                    candidate = v.co + delta.normalized() * max_pinch_disp
                new_positions[v.index] = candidate

        for i, v in enumerate(bm.verts):
            v.co = new_positions[i]

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

def run_smooth_large_plates(obj, protect_angle_rad, strength, passes):
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bm.normal_update()

    locked_verts = set()
    for e in bm.edges:
        if len(e.link_faces) == 2:
            ang = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
            if ang >= protect_angle_rad:
                locked_verts.add(e.verts[0].index)
                locked_verts.add(e.verts[1].index)
        elif len(e.link_faces) < 2:
            locked_verts.add(e.verts[0].index)
            locked_verts.add(e.verts[1].index)

    border_buffer = set()
    for v in bm.verts:
        if v.index not in locked_verts:
            if any(e.other_vert(v).index in locked_verts for e in v.link_edges):
                border_buffer.add(v.index)

    neighbors = [[e.other_vert(v).index for e in v.link_edges] for v in bm.verts]

    lam = strength * 0.5
    mu = -lam * 1.02

    for _ in range(passes):
        coords_1 = [v.co.copy() for v in bm.verts]
        for i, nbrs in enumerate(neighbors):
            if i in locked_verts or not nbrs:
                continue
            factor = lam * 0.35 if i in border_buffer else lam
            avg = Vector((0.0, 0.0, 0.0))
            for ni in nbrs:
                avg += bm.verts[ni].co
            avg /= len(nbrs)
            coords_1[i] = bm.verts[i].co.lerp(avg, factor)

        for i, v in enumerate(bm.verts):
            v.co = coords_1[i]

        coords_2 = [v.co.copy() for v in bm.verts]
        for i, nbrs in enumerate(neighbors):
            if i in locked_verts or not nbrs:
                continue
            factor = mu * 0.35 if i in border_buffer else mu
            avg = Vector((0.0, 0.0, 0.0))
            for ni in nbrs:
                avg += bm.verts[ni].co
            avg /= len(nbrs)
            delta = avg - bm.verts[i].co
            coords_2[i] = bm.verts[i].co + delta * factor

        for i, v in enumerate(bm.verts):
            v.co = coords_2[i]

    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

def _build_mouth_rotation_euler(out_norm):
    """
    Maps local +Y to outward surface normal `out_norm`, local +Z to world up,
    and local +X to horizontal right across the face.
    """
    y_axis = out_norm.normalized()
    up_ref = Vector((0.0, 0.0, 1.0))
    if abs(y_axis.dot(up_ref)) > 0.98:
        up_ref = Vector((0.0, 1.0, 0.0))
    x_axis = up_ref.cross(y_axis).normalized()
    z_axis = y_axis.cross(x_axis).normalized()

    rot_mat = Matrix((
        (x_axis.x, y_axis.x, z_axis.x, 0.0),
        (x_axis.y, y_axis.y, z_axis.y, 0.0),
        (x_axis.z, y_axis.z, z_axis.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    return rot_mat.to_euler('XYZ')

def _raycast_surface_point(context, target_obj, facing, pos_x_pct, pos_z_pct):
    """Finds the world-space surface point and outward normal on `target_obj` for mouth placement."""
    depsgraph = context.evaluated_depsgraph_get()
    eval_obj = target_obj.evaluated_get(depsgraph)
    world_mat = target_obj.matrix_world
    inv_world = world_mat.inverted()
    normal_mat = world_mat.to_3x3().inverted().transposed()

    bbox = [world_mat @ Vector(c) for c in target_obj.bound_box]
    min_x, max_x = min(v.x for v in bbox), max(v.x for v in bbox)
    min_y, max_y = min(v.y for v in bbox), max(v.y for v in bbox)
    min_z, max_z = min(v.z for v in bbox), max(v.z for v in bbox)

    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5
    span_x = max(max_x - min_x, 1e-4)
    span_y = max(max_y - min_y, 1e-4)
    span_z = max(max_z - min_z, 1e-4)

    pz = min_z + span_z * (pos_z_pct / 100.0)
    horiz_offset = (pos_x_pct / 100.0)

    if facing == '-Y':
        ray_start = Vector((cx + span_x * horiz_offset, min_y - span_y * 0.5, pz))
        ray_end = Vector((cx + span_x * horiz_offset, max_y + span_y * 0.5, pz))
        fallback_dir = Vector((0.0, -1.0, 0.0))
    elif facing == '+Y':
        ray_start = Vector((cx - span_x * horiz_offset, max_y + span_y * 0.5, pz))
        ray_end = Vector((cx - span_x * horiz_offset, min_y - span_y * 0.5, pz))
        fallback_dir = Vector((0.0, 1.0, 0.0))
    elif facing == '+X':
        ray_start = Vector((max_x + span_x * 0.5, cy + span_y * horiz_offset, pz))
        ray_end = Vector((min_x - span_x * 0.5, cy + span_y * horiz_offset, pz))
        fallback_dir = Vector((1.0, 0.0, 0.0))
    else:
        ray_start = Vector((min_x - span_x * 0.5, cy - span_y * horiz_offset, pz))
        ray_end = Vector((max_x + span_x * 0.5, cy - span_y * horiz_offset, pz))
        fallback_dir = Vector((-1.0, 0.0, 0.0))

    local_start = inv_world @ ray_start
    local_dir = (inv_world @ ray_end) - local_start
    hit, local_loc, local_norm, _ = eval_obj.ray_cast(local_start, local_dir)
    if hit:
        world_loc = world_mat @ local_loc
        world_norm = (normal_mat @ local_norm).normalized()
        world_norm.z *= 0.35
        if world_norm.length > 1e-5:
            world_norm.normalize()
        else:
            world_norm = fallback_dir
        return world_loc, world_norm

    return (ray_start + ray_end) * 0.5, fallback_dir

def _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature):
    """
    Computes smooth upper and lower lip centerline points for t in [-1, 1].
    Both lips meet cleanly at the corners t = -1 and t = +1.
    """
    x = t * half_w
    corner_t = t * t
    y_wrap = -(curvature * half_w * 0.72 * corner_t) - (d * 0.65 * curvature * corner_t)

    smile_z = expr * (h * 0.65) * corner_t
    env = math.cos(t * math.pi * 0.5)
    env_sq = env * env

    base_sep = h * 0.22
    open_sep = h * 0.85 * openness
    half_gap = (base_sep + open_sep) * 0.5 * env_sq

    cupid = 1.0 - (0.12 * openness * math.exp(-((t * 4.0) ** 2)))
    z_up = smile_z + half_gap * cupid
    z_lo = smile_z - half_gap
    return x, y_wrap, z_up, z_lo, env

def build_custom_mouth_bmesh(settings):
    """
    Constructs a clean 3D customizable mouth mesh using tangent-aligned cross-section frames
    so changing Mouth Width, Expression, Openness, or Curvature never pinches or distorts the lips.
    """
    bm = bmesh.new()
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.0, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)
    style = settings.mouth_style

    segs = 28
    half_w = w * 0.5

    def add_lip_tube(is_upper):
        ring_segs = 18
        rings = []
        base_rz = h * (0.22 if is_upper else 0.25)
        base_ry = d * (0.95 if is_upper else 1.00)

        pts = []
        envs = []
        for i in range(segs + 1):
            t = (i / segs) * 2.0 - 1.0
            x, y_wrap, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
            pts.append(Vector((x, y_wrap, z_up if is_upper else z_lo)))
            envs.append(env)

        for i in range(segs + 1):
            p = pts[i]
            env = envs[i]

            taper = 0.04 + 0.96 * (env ** 0.85)
            rz = max(0.000015, base_rz * taper)
            ry = max(0.00002, base_ry * taper)

            ring = []
            t_norm = abs(p.x) / max(half_w, 1e-5)
            for k in range(ring_segs):
                ang = (2.0 * math.pi * k) / ring_segs
                sin_a = math.sin(ang)
                cos_a = math.cos(ang)
                # Flare the outer skin-side skirt smoothly backward so the lip blends into the cheek
                outer_side = sin_a if is_upper else -sin_a
                skirt_flare = max(0.0, outer_side) ** 1.6
                vy = p.y - (ry * 0.75 * (t_norm * t_norm)) + cos_a * ry - (ry * 0.45 * skirt_flare)
                vz = p.z + sin_a * (rz * (1.0 + 0.28 * skirt_flare))
                ring.append(bm.verts.new((p.x, vy, vz)))
            rings.append(ring)

        bm.faces.new(list(reversed(rings[0])))
        for i in range(segs):
            r0, r1 = rings[i], rings[i + 1]
            for k in range(ring_segs):
                kn = (k + 1) % ring_segs
                bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
        bm.faces.new(rings[-1])

    if style == 'CARVE':
        front_y = d * 1.35
        back_y = -d * 1.65
        upper_front, upper_back = [], []
        lower_front, lower_back = [], []
        for i in range(segs + 1):
            t = (i / segs) * 2.0 - 1.0
            x, y_wrap, z_up, z_lo, env = _eval_lip_centerlines(t, half_w * 0.92, h, d, expr, max(0.15, openness), curvature)
            min_gap = h * 0.12 * env
            if (z_up - z_lo) < min_gap:
                mid_z = (z_up + z_lo) * 0.5
                z_up = mid_z + min_gap * 0.5
                z_lo = mid_z - min_gap * 0.5
            upper_front.append(bm.verts.new((x, y_wrap + front_y, z_up)))
            upper_back.append(bm.verts.new((x, y_wrap + back_y, z_up)))
            lower_front.append(bm.verts.new((x, y_wrap + front_y, z_lo)))
            lower_back.append(bm.verts.new((x, y_wrap + back_y, z_lo)))

        for i in range(segs):
            bm.faces.new((upper_front[i], upper_front[i + 1], lower_front[i + 1], lower_front[i]))
            bm.faces.new((upper_back[i + 1], upper_back[i], lower_back[i], lower_back[i + 1]))
            bm.faces.new((upper_back[i], upper_back[i + 1], upper_front[i + 1], upper_front[i]))
            bm.faces.new((lower_front[i], lower_front[i + 1], lower_back[i + 1], lower_back[i]))
        bm.faces.new((upper_back[0], upper_front[0], lower_front[0], lower_back[0]))
        bm.faces.new((upper_front[-1], upper_back[-1], lower_back[-1], lower_front[-1]))
    else:
        add_lip_tube(True)
        add_lip_tube(False)

        if style == 'OPEN_TEETH' and openness > 0.12:
            teeth_n = settings.mouth_teeth_count
            tooth_w = (w * 0.58) / max(2, teeth_n)
            tooth_d = d * 0.42
            for idx in range(teeth_n):
                u = ((idx + 0.5) / teeth_n) * 2.0 - 1.0
                t = u * 0.62
                x, y_wrap, z_up, z_lo, _ = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
                inner_gap = max(0.0, (z_up - z_lo) - h * 0.24)
                tooth_h = min(h * 0.28 * openness, inner_gap * 0.46)
                if tooth_h > 0.00005:
                    t_up = bmesh.ops.create_cube(bm, size=1.0)
                    bmesh.ops.scale(bm, vec=(tooth_w * 0.84, tooth_d, tooth_h), verts=t_up["verts"])
                    bmesh.ops.translate(bm, vec=(x, y_wrap + tooth_d * 0.15, z_up - h * 0.10 - tooth_h * 0.45), verts=t_up["verts"])

                    t_lo = bmesh.ops.create_cube(bm, size=1.0)
                    bmesh.ops.scale(bm, vec=(tooth_w * 0.80, tooth_d, tooth_h * 0.85), verts=t_lo["verts"])
                    bmesh.ops.translate(bm, vec=(x, y_wrap + tooth_d * 0.15, z_lo + h * 0.10 + tooth_h * 0.40), verts=t_lo["verts"])

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        f.smooth = True
    return bm

def build_mouth_cavity_bmesh(settings):
    """Builds the interior cavity cutter plug matched to the upper and lower lip centerlines."""
    bm = bmesh.new()
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.18, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)

    segs = 28
    half_w = w * 0.44
    front_y = d * 1.35
    back_y = -d * 1.65

    upper_front, upper_back = [], []
    lower_front, lower_back = [], []
    for i in range(segs + 1):
        t = (i / segs) * 2.0 - 1.0
        x, y_wrap, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
        min_gap = h * 0.12 * env
        if (z_up - z_lo) < min_gap:
            mid_z = (z_up + z_lo) * 0.5
            z_up = mid_z + min_gap * 0.5
            z_lo = mid_z - min_gap * 0.5
        upper_front.append(bm.verts.new((x, y_wrap + front_y, z_up)))
        upper_back.append(bm.verts.new((x, y_wrap + back_y, z_up)))
        lower_front.append(bm.verts.new((x, y_wrap + front_y, z_lo)))
        lower_back.append(bm.verts.new((x, y_wrap + back_y, z_lo)))

    for i in range(segs):
        bm.faces.new((upper_front[i], upper_front[i + 1], lower_front[i + 1], lower_front[i]))
        bm.faces.new((upper_back[i + 1], upper_back[i], lower_back[i], lower_back[i + 1]))
        bm.faces.new((upper_back[i], upper_back[i + 1], upper_front[i + 1], upper_front[i]))
        bm.faces.new((lower_front[i], lower_front[i + 1], lower_back[i + 1], lower_back[i]))
    bm.faces.new((upper_back[0], upper_front[0], lower_front[0], lower_back[0]))
    bm.faces.new((upper_front[-1], upper_back[-1], lower_back[-1], lower_front[-1]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        f.smooth = True
    return bm

def auto_size_mouth_to_figure(figure_obj, settings):
    """Sets mouth width, height, and depth proportionally to the figure's bounding box."""
    if figure_obj is None or figure_obj.type != 'MESH':
        return
    dims = figure_obj.dimensions
    max_dim = max(dims.x, dims.y, dims.z, 1e-4)
    unit_scale = 1.0 if max_dim > 2.0 else 0.001
    settings["_unit_scale"] = unit_scale

    horiz_span = min(dims.x, dims.y) if min(dims.x, dims.y) > 1e-5 else max(dims.x, dims.y)
    ref_span = min(horiz_span, dims.z * 0.55) if dims.z > 1e-5 else horiz_span
    ref_mm = max(1.0, ref_span / unit_scale)

    width_mm = round(ref_mm * 0.11, 2)
    height_mm = round(width_mm * 0.36, 2)
    depth_mm = round(width_mm * 0.20, 2)

    settings.mouth_width_mm = max(0.5, min(100.0, width_mm))
    settings.mouth_height_mm = max(0.2, min(60.0, height_mm))
    settings.mouth_depth_mm = max(0.1, min(30.0, depth_mm))

def build_or_update_mouth_object(context, figure_obj, settings):
    """
    Rebuilds the customizable mouth object cleanly from scratch on every update
    (preserving its placed location/rotation) so live slider adjustments produce
    100% identical, artifact-free geometry as initial placement.
    """
    mouth_name = f"{figure_obj.name}_CustomMouth"
    saved_loc = None
    saved_rot = None

    for obj in list(bpy.data.objects):
        if obj.get("is_ai3d_mouth_cavity"):
            m = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if m and m.users == 0:
                bpy.data.meshes.remove(m)
        elif obj.get("is_ai3d_mouth"):
            if obj.parent == figure_obj and saved_loc is None:
                saved_loc = obj.location.copy()
                saved_rot = obj.rotation_euler.copy()
            m = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if m and m.users == 0:
                bpy.data.meshes.remove(m)

    max_dim = max(figure_obj.dimensions.x, figure_obj.dimensions.y, figure_obj.dimensions.z, 1e-4)
    settings["_unit_scale"] = 1.0 if max_dim > 2.0 else 0.001

    bm = build_custom_mouth_bmesh(settings)
    mesh = bpy.data.meshes.new(mouth_name)
    bm.to_mesh(mesh)
    bm.free()

    mouth_obj = bpy.data.objects.new(mouth_name, mesh)
    mouth_obj["is_ai3d_mouth"] = True
    if figure_obj.users_collection:
        figure_obj.users_collection[0].objects.link(mouth_obj)
    else:
        context.collection.objects.link(mouth_obj)

    mouth_obj.parent = figure_obj
    mouth_obj.matrix_parent_inverse = figure_obj.matrix_world.inverted()
    mouth_obj.rotation_mode = 'XYZ'
    mouth_obj.scale = (1.0, 1.0, 1.0)

    if getattr(settings, "mouth_use_custom_pos", False) and saved_loc is not None:
        mouth_obj.location = saved_loc
        mouth_obj.rotation_euler = saved_rot
    else:
        loc, out_norm = _raycast_surface_point(
            context,
            figure_obj,
            settings.mouth_facing,
            settings.mouth_pos_x,
            settings.mouth_pos_z,
        )
        mouth_obj.rotation_euler = _build_mouth_rotation_euler(out_norm)
        mouth_obj.location = loc

    return mouth_obj

def orient_and_place_mouth(mouth_obj, world_loc, out_norm):
    """Aligns `mouth_obj` local +Y to `out_norm` and local +Z to world up at `world_loc`."""
    mouth_obj.rotation_mode = 'XYZ'
    mouth_obj.rotation_euler = _build_mouth_rotation_euler(out_norm)
    mouth_obj.location = world_loc

def place_mouth_at_world_hit(context, figure_obj, settings, world_loc, world_norm):
    """Creates/updates the mouth and places it at an explicit surface hit point & normal."""
    settings.mouth_use_custom_pos = True
    mouth_obj = build_or_update_mouth_object(context, figure_obj, settings)
    adj_norm = world_norm.normalized()
    adj_norm.z *= 0.35
    if adj_norm.length > 1e-5:
        adj_norm.normalize()
    else:
        adj_norm = world_norm.normalized()
    orient_and_place_mouth(mouth_obj, world_loc, adj_norm)
    return mouth_obj
