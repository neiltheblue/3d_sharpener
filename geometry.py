import bpy
import bmesh
from mathutils import Vector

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

    # Tight sigma_n (~8 to 14 deg) protects shallow fabric creases, rivets, and panel seams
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

        # Smoothed vertex normals for artifact-free micro-relief restoration
        smooth_normals = []
        for i, v in enumerate(bm.verts):
            n_sum = v.normal.copy()
            for ni in neighbors[i]:
                n_sum += bm.verts[ni].normal
            smooth_normals.append(n_sum.normalized() if n_sum.length > 1e-6 else v.normal.copy())

        # 1. Tight-threshold bilateral normal filtering (sharpens bevels, preserves shallow creases)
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

        # 2. Fit vertices to sharpened face normals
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

        # 3. Restore and boost fine micro-relief (rivets, straps, cloth folds) along smoothed normals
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

        # Count how many sharp edges meet at each vertex to filter out isolated triangle noise
        sharp_edge_count = [0] * len(bm.verts)
        sharp_edge_set = set()
        for e in bm.edges:
            if len(e.link_faces) == 2:
                ang = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
                if ang >= angle_rad:
                    sharp_edge_set.add(e.index)
                    sharp_edge_count[e.verts[0].index] += 1
                    sharp_edge_count[e.verts[1].index] += 1

        # Keep only vertices belonging to continuous edge chains (2+ connected sharp edges)
        crease_verts = {i for i, count in enumerate(sharp_edge_count) if count >= 2}
        if not crease_verts:
            break

        # Smooth the crease line itself slightly along the chain so corners don't jag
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
                # Slide purely along the edge tangent to straighten jagged stair-steps
                new_positions[vi] = v.co.lerp(line_mid, chain_smooth)

        # Gently draw 1-ring neighbor vertices toward the crease line to tighten the bevel radius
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
